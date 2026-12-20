"""Reconcile committed scientific publications with an isolated sparse index."""

from collections import Counter
from hashlib import sha256
import json
import os
import re
from typing import Protocol
from unicodedata import normalize
from urllib.parse import urlsplit
from uuid import UUID, NAMESPACE_URL, uuid5

import httpx

from .service import _result


class IndexUnavailable(RuntimeError):
    pass


class UnsafeContent(ValueError):
    pass


class EnrichmentIndexBackend(Protocol):
    def replace(self, doc_id: str, kb_version: int, points: list[dict]) -> None: ...
    def delete(self, doc_id: str) -> None: ...
    def search(self, vector: dict, limit: int) -> list[dict]: ...


def sparse_vector(text):
    """Stable lexical term weights, using the same function for queries."""
    text = normalize("NFKC", text).casefold().translate(str.maketrans("يك", "یک"))
    counts = Counter(int.from_bytes(sha256(word.encode()).digest()[:4], "big")
                     for word in re.findall(r"[^\W_]+", text))
    indices = sorted(counts)
    return {"indices": indices, "values": [float(counts[i]) for i in indices]}


def _chunks(text, size=1200):
    # Fixed Unicode character windows, with a word boundary where available.
    while text:
        end = min(size, len(text))
        if end < len(text):
            boundary = text.rfind(" ", size // 2, end)
            if boundary > 0:
                end = boundary
        chunk, text = text[:end].strip(), text[end:].lstrip()
        if chunk:
            yield chunk


def _public_content(text):
    # The scientific gate approves public educational content. Reject common
    # contact/account identifiers as an additional check before external export.
    normalized = normalize("NFKC", text).translate(str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    if re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+|(?<!\d)(?:\+98|0098|0)?9\d{9}(?!\d)|\bIR\s*\d{24}\b|(?<!\d)(?:\d[ -]?){16}(?!\d)|(?:کد ملی|شماره حساب|شماره کارت)\s*[:：]?\s*\d", normalized, re.I):
        raise UnsafeContent("UNSAFE_CONTENT")


def publication_points(item):
    package = item["reindex"]
    if item["status"] != "published" or package["operation"] != "upsert" or not item["published_at"]:
        raise UnsafeContent("UNSAFE_CONTENT")
    doc = package["document"]
    if doc["kind"] not in ("approved_answer", "new_source") or doc["credit_role"] not in ("direct_author", "editorial_supervision"):
        raise UnsafeContent("UNSAFE_CONTENT")
    for field in ("question", "text", "source_title"):
        _public_content(doc[field])
    texts = list(_chunks(doc["text"]))
    points = []
    for index, chunk in enumerate(texts):
        metadata = {
            "doc_id": package["document_id"], "kb_version": package["revision"],
            "source_type": doc["kind"], "attribution_type": doc["credit_role"],
            "published_at": item["published_at"], "source_title": doc["source_title"],
            "question": doc["question"], "text": chunk, "chunk_index": index,
        }
        vector = sparse_vector(doc["question"] + " " + chunk)
        if not vector["indices"]:
            raise UnsafeContent("UNSAFE_CONTENT")
        points.append({"id": str(uuid5(NAMESPACE_URL, f"{package['document_id']}:{package['revision']}:{index}")),
                       "payload": metadata, "vector": {"text": vector}})
    return points


class InMemoryEnrichmentBackend:
    def __init__(self):
        self.points = {}

    def delete(self, doc_id):
        self.points = {key: value for key, value in self.points.items() if value["payload"]["doc_id"] != doc_id}

    def replace(self, doc_id, kb_version, points):
        self.delete(doc_id)
        self.points.update({point["id"]: point for point in points})


    def search(self, vector, limit):
        query = dict(zip(vector["indices"], vector["values"]))
        matches = []
        for point in tuple(self.points.values()):
            vector = point["vector"]["text"]
            score = sum(query.get(index, 0) * weight for index, weight in zip(vector["indices"], vector["values"]))
            if score > 0:
                matches.append({"id": point["id"], "score": score, "payload": point["payload"]})
        return sorted(matches, key=lambda match: (-match["score"], match["id"]))[:limit]


class QdrantEnrichmentBackend:
    def __init__(self, url, collection, *, api_key=None, timeout=10, transport=None):
        parsed = urlsplit(url or "")
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in ("", "/") or not 0 < timeout <= 60
                or not re.fullmatch(r"phase4_enrichment_[a-z0-9_]{1,60}", collection or "")):
            raise IndexUnavailable("INDEX_UNAVAILABLE")
        self.base = url.rstrip("/") + "/collections/" + collection
        self.timeout = timeout
        self.transport = transport
        self.headers = {"api-key": api_key} if api_key else {}

    def _request(self, method, suffix="", payload=None, *, missing=False):
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport, headers=self.headers,
                              follow_redirects=False, trust_env=False) as client:
                response = client.request(method, self.base + suffix, json=payload)
                if missing and response.status_code == 404:
                    return None
                response.raise_for_status()
                result = response.json()
                if result.get("status") != "ok":
                    raise ValueError()
                return result.get("result")
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, AttributeError, RecursionError):
            raise IndexUnavailable("INDEX_UNAVAILABLE") from None

    def search(self, vector, limit):
        result = self._request("POST", "/points/query", {
            "query": vector, "using": "text", "limit": limit,
            "score_threshold": 0.001, "with_payload": ["doc_id", "kb_version", "chunk_index"],
            "with_vector": False,
        })
        if not isinstance(result, dict) or not isinstance(result.get("points"), list):
            raise IndexUnavailable("INDEX_UNAVAILABLE")
        return result["points"][:limit]

    def _ensure_collection(self):
        info = self._request("GET", missing=True)
        if info is None:
            try:
                self._request("PUT", payload={"vectors": {}, "sparse_vectors": {"text": {}}})
            except IndexUnavailable:
                # A concurrent worker may have created the collection.
                pass
            info = self._request("GET")
        try:
            params = info["config"]["params"]
            valid = params["vectors"] == {} and set(params["sparse_vectors"]) == {"text"}
        except (KeyError, TypeError):
            valid = False
        if not valid:
            raise IndexUnavailable("INDEX_UNAVAILABLE")

    def _mutate(self, method, suffix, payload):
        result = self._request(method, suffix, payload)
        if not isinstance(result, dict) or result.get("status") != "completed":
            raise IndexUnavailable("INDEX_UNAVAILABLE")

    def _delete(self, doc_id, *, keep_version=None):
        selection = {"must": [{"key": "doc_id", "match": {"value": doc_id}}]}
        if keep_version is not None:
            selection["must_not"] = [{"key": "kb_version", "match": {"value": keep_version}}]
        self._mutate("POST", "/points/delete?wait=true&ordering=strong", {"filter": selection})

    def delete(self, doc_id):
        self._ensure_collection()
        self._delete(doc_id)

    def replace(self, doc_id, kb_version, points):
        self._ensure_collection()
        self._mutate("PUT", "/points?wait=true&ordering=strong", {"points": points})
        self._delete(doc_id, keep_version=kb_version)


def configured_backend(environ=None):
    environ = os.environ if environ is None else environ
    try:
        return QdrantEnrichmentBackend(
            environ.get("PHASE4_ENRICHMENT_QDRANT_URL"), environ.get("PHASE4_ENRICHMENT_COLLECTION"),
            api_key=environ.get("PHASE4_ENRICHMENT_QDRANT_KEY"),
            timeout=float(environ.get("PHASE4_ENRICHMENT_QDRANT_TIMEOUT", "10")))
    except ValueError:
        raise IndexUnavailable("INDEX_UNAVAILABLE") from None


def _sync_state(conn, operation, item_id=None, payload=None):
    return _result(conn.execute(
        "SELECT coach_l1.enrichment_index_sync(%s,%s::uuid,%s::jsonb) AS result",
        (operation, str(UUID(str(item_id))) if item_id is not None else None, json.dumps(payload or {}))))


def list_sync(conn, *, pending_only=False, offset=0):
    if type(offset) is not int or not 0 <= offset <= 100000:
        raise ValueError()
    return _sync_state(conn, "list", payload={"pending_only": pending_only, "offset": offset})


def sync_item(conn, item_id, backend=None):
    """Lock the latest committed revision through external apply and acknowledgement.

    Call in a transaction separate from publish/rollback. A failed or interrupted
    acknowledgement can be replayed using deterministic point IDs and deletion.
    """
    with conn.transaction():
        item = _sync_state(conn, "claim", item_id)
        package = item["reindex"]
        try:
            backend = backend if backend is not None else configured_backend()
            if package["operation"] == "delete":
                backend.delete(package["document_id"])
            else:
                backend.replace(package["document_id"], package["revision"], publication_points(item))
            status, error = "synced", None
        except UnsafeContent:
            # Remove an older published version if this publication is unsafe.
            try:
                backend.delete(package["document_id"])
                status, error = "sync_failed", "UNSAFE_CONTENT"
            except IndexUnavailable:
                status, error = "sync_failed", "INDEX_UNAVAILABLE"
        except IndexUnavailable:
            status, error = "sync_failed", "INDEX_UNAVAILABLE"
        return _sync_state(conn, "finish", item_id,
                           {"revision": item["revision"], "status": status, "error": error})
