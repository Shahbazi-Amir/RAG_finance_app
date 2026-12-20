"""Live scientific evidence. The index supplies ranks and PostgreSQL supplies content."""

from dataclasses import dataclass
from hashlib import sha256
import json
import logging
from math import isfinite
import re
from uuid import NAMESPACE_URL, UUID, uuid5

import psycopg
from psycopg.rows import dict_row

from .reindex import (
    IndexUnavailable, QdrantEnrichmentBackend, UnsafeContent, configured_backend, publication_points, sparse_vector,
)

log = logging.getLogger(__name__)
_CREDIT = {"direct_author", "editorial_supervision"}
_TYPES = {"approved_answer": "curated_qa_enrichment", "new_source": "approved_new_source"}
# Only generic finance vocabulary can cross the enrichment search boundary.
_TERMS = frozenset("""صندوق اضطراری ذخیره بودجه بودجه‌بندی مالی سواد درآمد هزینه پس پس‌انداز انداز بدهی اقساط قسط
    اعتبار وام قرض سرمایه سرمایه‌گذاری گذاری ریسک نقدینگی تورم بهره مرکب ساده ثروت خالص بازنشستگی بازده
    بیمه مالیات دارایی تعهد مسکن هدیه جریان نقد سبد تنوع فرصت خرید قدرت حساب سپرده بانک صندوق‌ها
    سود کارمزد برنامه برنامه‌ریزی اقتصاد معیشت نقدشوندگی نرخ ابتدا مدیریت هدف کسر مازاد پول
    اضافه برداشت استطاعت فقر اشتغال کسب‌وکار""".split())


@dataclass(frozen=True)
class EnrichmentChunk:
    chunk_id: str
    doc_id: str
    kb_version: int
    chunk_index: int
    source_type: str
    attribution_type: str
    source_title: str
    publication_generation: str
    rank: int
    score: float
    text: str

    def citation(self):
        return {key: getattr(self, key) for key in (
            "doc_id", "kb_version", "chunk_index", "source_type", "attribution_type",
            "source_title", "publication_generation", "rank", "score",
        )} | {"source_kind": "enrichment", "locator": f"{self.doc_id}#{self.chunk_index}"}


class DualSourceRetrievalAdapter:
    def __init__(self, backend, connection):
        self.backend = backend
        self.connection = connection

    def version(self):
        try:
            with self.connection() as conn:
                rows = conn.execute(
                    """SELECT id, revision, sync_status, synced_revision, published_at::text AS published_at
                       FROM coach_l1.enrichment_drafts WHERE status='published' ORDER BY id"""
                ).fetchall()
            snapshot = [tuple(row[key] for key in ("id", "revision", "sync_status", "synced_revision", "published_at"))
                        for row in rows]
            return sha256(json.dumps(snapshot, default=str).encode()).hexdigest()
        except (psycopg.Error, OSError, RuntimeError, TimeoutError):
            log.warning("PHASE4_ENRICHMENT_UNAVAILABLE stage=publication_read")
            return None

    def search(self, question):
        text = question.translate(str.maketrans("يك", "یک"))
        tokens = [word for word in re.findall(r"[^\W_]+(?:\u200c[^\W_]+)*", text) if word in _TERMS]
        if not tokens:
            return []
        try:
            hits = self.backend.search(sparse_vector(" ".join(dict.fromkeys(tokens))), 16)
            candidates = {}
            for hit in hits:
                p = hit["payload"]
                ident = UUID(p["doc_id"].removeprefix("enrichment-"))
                if (p["doc_id"] != f"enrichment-{ident}" or type(p["kb_version"]) is not int
                        or type(p["chunk_index"]) is not int or p["chunk_index"] < 0
                        or type(hit["score"]) not in (int, float) or not isfinite(hit["score"])
                        or hit["score"] <= 0):
                    continue
                candidates.setdefault(ident, []).append(hit)
            if not candidates:
                return []
            with self.connection() as conn:
                rows = conn.execute(
                    """SELECT id, kind, question, content, source_title, credit_role, status, revision,
                              published_at::text AS published_at
                       FROM coach_l1.enrichment_drafts
                       WHERE id=ANY(%s) AND status='published' AND sync_status='synced'
                             AND synced_revision=revision AND published_at IS NOT NULL""",
                    (list(candidates),),
                ).fetchall()
            published = {}
            for row in rows:
                item = {**row, "reindex": {"operation": "upsert", "document_id": f"enrichment-{row['id']}",
                    "revision": row["revision"], "document": {
                        "kind": row["kind"], "question": row["question"], "text": row["content"],
                        "source_title": row["source_title"], "credit_role": row["credit_role"],
                    }}}
                try:
                    published.update((point["id"], point["payload"]) for point in publication_points(item))
                except UnsafeContent:
                    continue
            result, seen = [], set()
            for rank, hit in enumerate(hits, 1):
                doc = published.get(hit["id"])
                if doc is None or hit["id"] in seen or any(
                    hit["payload"][key] != doc[key] for key in ("doc_id", "kb_version", "chunk_index")
                ):
                    continue
                seen.add(hit["id"])
                result.append(EnrichmentChunk(
                    "enrichment:" + hit["id"], doc["doc_id"], doc["kb_version"], doc["chunk_index"],
                    _TYPES[doc["source_type"]], doc["attribution_type"], doc["source_title"],
                    doc["published_at"], rank, hit["score"], doc["text"],
                ))
            return result
        except (IndexUnavailable, psycopg.Error, OSError, TimeoutError, ValueError, TypeError, KeyError, AttributeError):
            log.warning("PHASE4_ENRICHMENT_UNAVAILABLE stage=search")
            return None

    @staticmethod
    def merge(frozen, chunks):
        seen = {" ".join(row["text"].split()) for row in frozen.get("top10", ())
                if isinstance(row, dict) and isinstance(row.get("text"), str)}
        context = frozen.get("context", frozen.get("text", ""))
        context = " ".join(context.split()) if isinstance(context, str) else ""
        chosen = []
        for chunk in chunks:
            text = " ".join(chunk.text.split())
            if text not in seen and text not in context:
                chosen.append(chunk)
                seen.add(text)
            if len(chosen) == 3:
                break
        return {**frozen, "_enrichment_chunks": tuple(chosen)} if chosen else frozen


def configured_retrieval(environ):
    dsn = environ.get("PHASE4_ENRICHMENT_READ_DSN")
    if not dsn:
        if environ.get("PHASE4_ENRICHMENT_COLLECTION"):
            log.warning("PHASE4_ENRICHMENT_UNAVAILABLE stage=configuration")
        return None

    def connect():
        opts = psycopg.conninfo.conninfo_to_dict(dsn)
        if opts.get("user") != "phase4_enrichment_reader":
            raise RuntimeError("INVALID_ENRICHMENT_READ_ROLE")
        conn = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=3,
                               options="-c default_transaction_read_only=on -c statement_timeout=1500")
        try:
            role = conn.execute(
                "SELECT rolname,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
            ).fetchone()
            if role != {"rolname": "phase4_enrichment_reader", "rolsuper": False, "rolbypassrls": False}:
                raise RuntimeError("INVALID_ENRICHMENT_READ_ROLE")
            return conn
        except BaseException:
            conn.close()
            raise

    try:
        backend = configured_backend(environ)
        if isinstance(backend, QdrantEnrichmentBackend):
            backend.timeout = min(backend.timeout, 2)
        return DualSourceRetrievalAdapter(backend, connect)
    except IndexUnavailable:
        log.warning("PHASE4_ENRICHMENT_UNAVAILABLE stage=configuration")
        return None


def generation_context(context, evidence, source):
    """Extend the pinned generator's actual evidence map before its prompt is sent."""
    chunks = source.get("_enrichment_chunks", ())
    if not chunks:
        return context
    rank = max(evidence, default=0)
    blocks = []
    known_text = {" ".join(text.split()) for _, text in evidence.values() if isinstance(text, str)}
    for chunk in chunks:
        rank += 1
        if " ".join(chunk.text.split()) in known_text:
            continue
        evidence[rank] = ({"chunk_id": chunk.chunk_id}, chunk.text)
        blocks.append(f"[{rank}] {chunk.chunk_id}\n{chunk.text}")
    return context + "\n\n" + "\n\n".join(blocks)


def citation_metadata(value, chunk_id):
    """Keep provenance typed and admit enrichment IDs only with a valid origin."""
    if not isinstance(value, dict):
        return None
    try:
        ident = UUID(value["doc_id"].removeprefix("enrichment-"))
        index, version = value["chunk_index"], value["kb_version"]
        expected = uuid5(NAMESPACE_URL, f"enrichment-{ident}:{version}:{index}")
        if (chunk_id != f"enrichment:{expected}" or value["doc_id"] != f"enrichment-{ident}"
                or type(index) is not int or index < 0
                or type(version) is not int or version <= 0 or value["source_kind"] != "enrichment"
                or value["source_type"] not in _TYPES.values() or value["attribution_type"] not in _CREDIT
                or not isinstance(value["source_title"], str) or not 1 <= len(value["source_title"]) <= 500
                or not isinstance(value["publication_generation"], str) or len(value["publication_generation"]) > 64
                or value["locator"] != f"enrichment-{ident}#{index}"
                or type(value["rank"]) is not int or not 1 <= value["rank"] <= 16
                or type(value["score"]) not in (float, int) or not isfinite(value["score"])):
            return None
        return {key: value[key] for key in (
            "source_kind", "doc_id", "kb_version", "chunk_index", "source_type", "attribution_type",
            "source_title", "publication_generation", "locator", "rank", "score",
        )}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
