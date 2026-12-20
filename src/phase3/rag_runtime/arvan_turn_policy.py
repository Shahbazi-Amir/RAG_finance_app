"""Local, private staging cache and daily admissions."""
from contextlib import closing
from datetime import datetime
from hashlib import sha256
import json
import os
import re
import sqlite3
import stat
import time
import unicodedata
from zoneinfo import ZoneInfo

from src.phase3.rag_runtime.answer_presentation import MAX_ANSWER_CLAIMS, has_main_answer, split_answer_artifacts
from src.phase3.rag_runtime.dispatch_claim_bridge import DispatchClaimDenied

_TEHRAN = ZoneInfo("Asia/Tehran")
_PERSIAN_LETTERS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک"})


def private_database(folder, name):
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise DispatchClaimDenied()
    path = folder / name
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o777 != 0o600:
            raise DispatchClaimDenied()
    finally:
        os.close(fd)
    return path


def _legacy_normalized_query(query):
    return " ".join(unicodedata.normalize("NFC", query).split())


def normalized_query(query):
    canonical = _legacy_normalized_query(query).translate(_PERSIAN_LETTERS)
    canonical = re.sub(" *\u200c(?: *\u200c)* *", "\u200c", canonical)
    # Keep internal punctuation, meaningful word boundaries and numeric suffixes.
    stem = canonical.rstrip("؟?")
    if stem and stem[-1] in ".!":
        prefix = stem[:-1].rstrip()
        if prefix and prefix[-1].isalpha():
            stem = prefix
    return stem.rstrip() or canonical


def account_key(value):
    return sha256(value.strip().lower().encode("utf-8")).hexdigest()


class ResponseCache:
    def __init__(self, folder, ttl_seconds, version, *, clock=time.time, compatible_versions=()):
        self.path = private_database(folder, "response-cache.sqlite3")
        self.ttl = ttl_seconds
        self.version = version
        self.compatible_versions = tuple(compatible_versions)
        self.clock = clock
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""CREATE TABLE IF NOT EXISTS response_cache(
                key TEXT PRIMARY KEY, expires REAL NOT NULL, payload TEXT NOT NULL,
                version TEXT)""")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(response_cache)")}
            if "version" not in columns:
                conn.execute("ALTER TABLE response_cache ADD COLUMN version TEXT")
            conn.execute("CREATE INDEX IF NOT EXISTS cache_expiry ON response_cache(expires)")
            conn.execute("CREATE INDEX IF NOT EXISTS cache_version ON response_cache(version)")

    def _key(self, query):
        return sha256(json.dumps([normalized_query(query), self.version, "persian-v1"]).encode()).hexdigest()

    def _legacy_key(self, query, version=None):
        return sha256(json.dumps([_legacy_normalized_query(query), version or self.version]).encode()).hexdigest()

    def _lookup_keys(self, query):
        yield self._key(query), self.version
        exact = _legacy_normalized_query(query)
        stem = exact.rstrip("؟?").rstrip()
        variants = dict.fromkeys((exact, stem, stem + "؟", stem + "?"))
        for version in (self.version, *self.compatible_versions):
            for variant in variants:
                yield self._legacy_key(variant, version), version

    def lookup(self, query, *, contextual, validate=None):
        if contextual:
            return None, "cache_miss", "CONTEXTUAL"
        with closing(sqlite3.connect(self.path)) as conn, conn:
            for key, candidate_version in self._lookup_keys(query):
                row = conn.execute(
                    "SELECT expires,payload,version FROM response_cache "
                    "WHERE key=? AND expires>? AND (version=? OR version IS NULL)",
                    (key, self.clock(), candidate_version)).fetchone()
                if row is None:
                    continue
                expires, raw, version = row
                try:
                    payload = json.loads(raw)
                except (ValueError, RecursionError):
                    payload = None
                if not isinstance(payload, dict) or (validate and not validate(payload)):
                    conn.execute(
                        "DELETE FROM response_cache WHERE key=? AND expires=? AND payload=?",
                        (key, expires, raw))
                    return None, "cache_fallback", "INVALID_CACHED_RESULT"
                if version is None:
                    conn.execute(
                        "UPDATE response_cache SET version=? WHERE key=? AND version IS NULL",
                        (candidate_version, key))
                return payload, "cache_hit", "VALID_RESULT"
        return None, "cache_miss", "ABSENT_OR_EXPIRED"

    def read(self, query, *, contextual):
        return self.lookup(query, contextual=contextual)[0]

    def save(self, query, producer, *, contextual):
        # A threaded answer may contain user-specific continuity. Only
        # context-independent answers enter the shared corpus cache.
        if (contextual or producer.get("outcome") != "ANSWER" or producer.get("issues") != []
                or producer.get("quote_fallback")):
            return
        claims = producer.get("claims")
        if not isinstance(claims, list) or not 1 <= len(claims) <= MAX_ANSWER_CLAIMS:
            return
        safe_claims = []
        for claim in claims:
            citation = claim.get("citation") if isinstance(claim, dict) else None
            if not isinstance(citation, dict) or not all(
                isinstance(value, str) and value.strip()
                for value in (claim.get("text"), citation.get("quote"), citation.get("chunk_id"))
            ):
                return
            checked = {"text": claim["text"], "citation": {
                "quote": citation["quote"], "chunk_id": citation["chunk_id"],
            }}
            if citation["chunk_id"].startswith("enrichment:"):
                from src.phase4.enrichment.live_retrieval import citation_metadata
                provenance = citation_metadata(citation.get("provenance"), citation["chunk_id"])
                if provenance is None:
                    return
                checked["citation"]["provenance"] = provenance
            safe_claims.append(checked)
        payload = {k: producer[k] for k in ("outcome", "issues", "model", "usage",
                   "semantic_support", "locator_openability", "answer_markdown") if k in producer}
        if "answer_markdown" in payload:
            markdown = payload["answer_markdown"]
            if not isinstance(markdown, str):
                return
            markdown, _ = split_answer_artifacts(markdown, {c["citation"]["chunk_id"] for c in safe_claims})
            if not has_main_answer(markdown):
                return
            payload["answer_markdown"] = markdown
        payload["claims"] = safe_claims
        now = self.clock()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DELETE FROM response_cache WHERE expires<=?", (now,))
            conn.execute("INSERT OR REPLACE INTO response_cache (key,expires,payload,version) VALUES (?,?,?,?)",
                         (self._key(query), now + self.ttl, json.dumps(payload), self.version))
        return True


class QuotaExceeded(Exception):
    def __init__(self, quota):
        self.quota = quota


class DailyQuota:
    def __init__(self, folder, config, *, clock=time.time):
        self.path = private_database(folder, "daily-quota.sqlite3")
        self.config = config
        self.clock = clock
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS admissions(
                owner TEXT NOT NULL, day TEXT NOT NULL, operation TEXT NOT NULL,
                PRIMARY KEY(owner,day,operation))""")
            conn.commit()

    def _policy(self, keys):
        default, overrides = self.config()
        matches = [overrides[key] for key in keys if key in overrides]
        # Resolve conflicting aliases conservatively.
        finite = [value for value in matches if value is not None]
        return min(finite) if finite else None if matches else default

    def _day(self):
        return datetime.fromtimestamp(self.clock(), _TEHRAN).date().isoformat()

    @staticmethod
    def _usage(conn, owner, day, limit):
        used = conn.execute("SELECT count(*) FROM admissions WHERE owner=? AND day=?",
                            (owner, day)).fetchone()[0]
        return {"limit": limit, "remaining": None if limit is None else max(0, limit - used)}

    def read(self, owner, keys):
        with closing(sqlite3.connect(self.path)) as conn:
            return self._usage(conn, owner, self._day(), self._policy(keys))

    def reserve(self, owner, keys, payload):
        limit, day = self._policy(keys), self._day()
        operation = sha256(json.dumps([payload[k] for k in (
            "requested_conversation_id", "client_message_id", "idempotency_key")]).encode()).hexdigest()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            current = self._usage(conn, owner, day, limit)
            if conn.execute("SELECT 1 FROM admissions WHERE owner=? AND day=? AND operation=?",
                            (owner, day, operation)).fetchone():
                return
            if current["remaining"] == 0:
                raise QuotaExceeded(current)
            conn.execute("INSERT INTO admissions VALUES(?,?,?)", (owner, day, operation))
