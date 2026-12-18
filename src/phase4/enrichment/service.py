"""Scientific review workflow and anonymous knowledge-gap capture."""

import json
from queue import Full, Queue
from threading import Lock, Thread
from uuid import UUID


class EnrichmentError(ValueError):
    def __init__(self, status, code):
        self.status = status
        self.code = code


def _result(cursor):
    row = cursor.fetchone()
    value = row["result"] if isinstance(row, dict) else row[0]
    if value is None:
        raise EnrichmentError(404, "NOT_FOUND")
    if isinstance(value, dict) and "error" in value:
        raise EnrichmentError(403 if value["error"] == "forbidden" else 409, value["error"].upper())
    return value


def manage(conn, operation, item_id=None, payload=None):
    payload = {} if payload is None else payload
    if not isinstance(payload, dict):
        raise ValueError()
    item_id = str(UUID(item_id)) if item_id is not None else None
    fields = {"question": 2000, "content": 50000, "source_title": 500}
    if operation in ("create", "edit"):
        allowed = {*fields, "credit_role"}
        if operation == "create":
            if not {*allowed, "kind"} <= payload.keys() <= {*allowed, "kind", "queue_id"}:
                raise ValueError()
            if payload["kind"] not in ("approved_answer", "new_source"):
                raise ValueError()
            if payload.get("queue_id") is not None:
                payload = {**payload, "queue_id": str(UUID(str(payload["queue_id"])))}
        elif not payload or not payload.keys() <= allowed:
            raise ValueError()
        for field, limit in fields.items():
            if field in payload and (not isinstance(payload[field], str) or not 1 <= len(payload[field].strip()) <= limit):
                raise ValueError()
        if "credit_role" in payload and payload["credit_role"] not in ("direct_author", "editorial_supervision"):
            raise ValueError()
    elif operation == "queue_status":
        if set(payload) != {"status"} or payload["status"] not in ("pending", "handled", "dismissed"):
            raise ValueError()
    elif payload:
        raise ValueError()
    return _result(conn.execute(
        "SELECT coach_l1.enrichment_manage(%s,%s::uuid,%s::jsonb) AS result",
        (operation, item_id, json.dumps(payload, ensure_ascii=False)),
    ))


def bank(conn, query):
    if not query.keys() <= {"q", "limit", "offset"}:
        raise ValueError()
    search = query.get("q", "").strip()
    limit, offset = int(query.get("limit", 20)), int(query.get("offset", 0))
    if len(search) > 200 or not 1 <= limit <= 100 or not 0 <= offset <= 100000:
        raise ValueError()
    return _result(conn.execute(
        "SELECT coach_l1.enrichment_bank(%s,%s,%s) AS result", (search, limit, offset),
    ))


def public_topic(question):
    # Only the category crosses the background queue. No raw text or user identifiers.
    for topic, terms in (
        ("budget", ("بودجه", "budget")), ("debt", ("بدهی", "debt")),
        ("saving", ("پس‌انداز", "پس انداز", "saving")),
        ("investment", ("سرمایه‌گذاری", "سرمایه گذاری", "investment")),
    ):
        if any(term in question.casefold() for term in terms):
            return topic
    return "general"


class KnowledgeGapHook:
    def __init__(self, connect):
        self.connect = connect
        self.pending = Queue(maxsize=128)
        self.lock = Lock()
        self.worker = None

    def capture(self, result, question):
        if result.get("outcome") != "NO_ANSWER":
            return
        try:
            self.pending.put_nowait(public_topic(question))
        except Full:
            return
        with self.lock:
            if self.worker is None:
                self.worker = Thread(target=self._run, daemon=True)
                try:
                    self.worker.start()
                except RuntimeError:
                    self.worker = None

    def _run(self):
        while True:
            topic = self.pending.get()
            try:
                with self.connect() as conn:
                    conn.execute("SELECT coach_l1.enrichment_enqueue(%s)", (topic,))
            except Exception:
                # Best effort: database failures cannot affect chat delivery.
                pass
            finally:
                self.pending.task_done()
