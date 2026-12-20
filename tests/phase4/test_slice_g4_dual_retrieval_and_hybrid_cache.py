"""Scientific publication and public/private cache boundaries on native PostgreSQL."""

from contextlib import contextmanager
import json
import sqlite3
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
from psycopg.conninfo import make_conninfo
import pytest

from apps.api.standalone import connection
from src.phase3.rag_runtime.arvan_live_dispatch import ArvanLiveDispatch, CommittedDispatchPermit, LiveAnswerStore
from src.phase3.rag_runtime.arvan_turn_policy import ResponseCache
from src.phase4.assessments.context import load_chat_presentation, load_private_coaching_brief
from src.phase4.billing.meter import TokenUsageMeter, meter_context, metered_call
from src.phase4.enrichment import service as editorial
from src.phase4.enrichment.live_retrieval import DualSourceRetrievalAdapter, configured_retrieval, generation_context
from src.phase4.enrichment.reindex import InMemoryEnrichmentBackend, IndexUnavailable, QdrantEnrichmentBackend, publication_points, sync_item
from src.phase4.orchestrator.chat_actions import turn_views
from src.phase4.orchestrator.hybrid_cache import GatewayPersonalizationAdapter, HybridCachePersonalizer
from src.phase4.orchestrator.router import Orchestrator
from test_slice_e2_rls_and_contracts import postgres, standalone_client  # noqa: F401
from test_slice_g2_coaching_brain import profile
from time import sleep, perf_counter

QUESTION = "صندوق اضطراری چیه؟"
FROZEN = "صندوق اضطراری ذخیره‌ای نقدشونده برای هزینه‌های پیش‌بینی‌نشده است."
CURATED = "صندوق اضطراری برای هزینه‌های ضروری و پیش‌بینی‌نشده کنار گذاشته می‌شود."


def owner_id(db, subject):
    return db.execute("SELECT owner_id FROM auth_l1.identity_links WHERE subject=%s", (subject,)).fetchone()[0]


@contextmanager
def owner_connection(owner):
    with connection("DB_APP_DSN", "history_app") as conn, conn.transaction():
        conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        yield conn


def build_dispatch(tmp_path, *, enrichment=None, personalizer=None):
    provider = Mock()
    worker = Mock(side_effect=lambda request, _: {
        "attempt_id": request["attempt_id"], "source": {
            "question": request["question"], "top10": [{"chunk_id": "frozen-1"}], "context": "[1] " + FROZEN,
        },
    })

    def classify(payload, _):
        q = json.loads(payload["messages"][1]["content"])["question"]
        return json.dumps({"action": "CALL_RAG", "intent": "FINANCIAL_KB", "standalone_query": q})

    def generate(source, attempt, turns=(), *, review=None):
        evidence = {1: ({"chunk_id": "frozen-1"}, FROZEN)}
        context = generation_context(source["context"], evidence, source)
        provider(context, turns)
        claims = [{"text": quote, "citation": {"chunk_id": item["chunk_id"], "quote": quote}}
                  for item, quote in evidence.values()]
        return {"outcome": "ANSWER", "issues": [], "answer_markdown": "\n\n".join(claim["text"] for claim in claims),
                "claims": claims}

    service = ArvanLiveDispatch(None, generate, LiveAnswerStore(tmp_path),
        orchestrator=Orchestrator(model="fixture", transport=classify, rewrite_follow_up=lambda query, _: query),
        enrichment=enrichment, hybrid=HybridCachePersonalizer(personalizer))
    service.cache = ResponseCache(tmp_path, 120, "fixture:g4")
    service.semantic_cache = ResponseCache(tmp_path, 120, "fixture:g4:semantic")
    service._exchange = worker
    return service, worker, provider


def turn(service, owner, number, *, question=QUESTION, turns=(), personalized=False):
    key = f"g4-attempt-{number}"
    bind = SimpleNamespace(attempt_id=key, attempt_request_id=key, attempt_trace_id=key,
                           owner_user_id=owner, resolved_conversation_id="conversation", digest=lambda: key)
    permit = Mock(spec=CommittedDispatchPermit)
    permit.binding = SimpleNamespace(engine_request_id=key, product_request_id=key, trace_id=key)
    permit.owner_id = owner
    done = Event()
    slot = (owner, "conversation")
    assert service.reserve_slot(slot)

    def presentation(_, __):
        from dataclasses import replace
        with owner_connection(owner) as conn:
            data = load_chat_presentation(conn, owner, None, question=question)
        return replace(data, private_brief_loader=lambda: load_private_coaching_brief(
            lambda _: connection("DB_APP_DSN", "history_app"), owner))

    def gate(decision):
        with owner_connection(owner) as conn:
            cards = turn_views(conn, owner, key, question, decision)
        return {**cards, "continue_advisory": True} if cards else None

    with meter_context(TokenUsageMeter(lambda: owner_connection(owner), key) if personalized else None):
        service.enqueue(permit, bind, question, key, turns, slot=slot, on_complete=lambda *_: done.set(),
                        presentation_loader=presentation if personalized else None,
                        financial_gate=gate if personalized else None)
    assert done.wait(8)
    return service.read(bind, key)


@pytest.fixture
def publications(standalone_client, monkeypatch):
    client, headers, db = standalone_client
    assert db.info.server_version == 170011
    member = headers("owner_a")
    client.get("/v1/profile", headers=member)
    owner = owner_id(db, "owner_a")
    db.execute("""CREATE ROLE phase4_enrichment_reader LOGIN NOSUPERUSER NOBYPASSRLS;
        GRANT USAGE ON SCHEMA coach_l1 TO phase4_enrichment_reader;
        GRANT SELECT (id,kind,question,content,source_title,credit_role,status,revision,published_at,
                      sync_status,synced_revision)
            ON coach_l1.enrichment_drafts TO phase4_enrichment_reader;
        CREATE POLICY enrichment_live_read ON coach_l1.enrichment_drafts
            FOR SELECT TO phase4_enrichment_reader USING (status='published');""")
    reader_dsn = make_conninfo(db.info.dsn, user="phase4_enrichment_reader")
    backend = InMemoryEnrichmentBackend()
    monkeypatch.setattr("src.phase4.enrichment.live_retrieval.configured_backend", lambda _: backend)
    reader = configured_retrieval({"PHASE4_ENRICHMENT_READ_DSN": reader_dsn})
    assert reader is not None
    org = db.execute("INSERT INTO coach_l1.organizations(name,slug) VALUES ('Review','g4-review') RETURNING id").fetchone()[0]
    db.execute("INSERT INTO coach_l1.organization_members (org_id,user_id,role) VALUES (%s,%s,'admin')", (org, owner))

    def publication(*, credit="direct_author", kind="approved_answer", content=CURATED, through=(), sync=False):
        with owner_connection(owner) as conn:
            row = editorial.manage(conn, "create", payload={"question": QUESTION, "kind": kind, "credit_role": credit,
                                   "content": content, "source_title": "منبع آموزشی تأییدشده"})
            for step in through:
                row = editorial.manage(conn, step, row["id"])
        if sync:
            with owner_connection(owner) as conn:
                sync_item(conn, row["id"], backend)
        return row

    return SimpleNamespace(reader=reader, backend=backend, owner=owner, create=publication)


def test_live_publication_provenance_and_rollback_invalidates_cache(publications, tmp_path):
    p = publications
    for status in ((), ("review",), ("review", "approve"), ("review", "approve", "publish")):
        row = p.create(content="نشانگر محتوای غیرمجاز", through=status)
        # Simulate a stale or compromised external index suggesting this document.
        ident = "enrichment-" + row["id"]
        forged = publication_points({"status": "published", "published_at": "fixture",
            "reindex": {"document_id": ident, "operation": "upsert", "revision": 1,
                        "document": {"kind": "approved_answer", "credit_role": "direct_author",
                                     "source_title": "مصنوعی", "question": QUESTION, "text": "نشانگر محتوای غیرمجاز"}}})
        p.backend.replace(ident, 1, forged)
    pending = p.reader.search(QUESTION)
    assert pending == []
    a = p.create(through=("review", "approve", "publish"), sync=True)
    b = p.create(credit="editorial_supervision", kind="new_source", content="اندوختهٔ فوری باید در دسترس باشد.",
                 through=("review", "approve", "publish"), sync=True)
    service, worker, provider = build_dispatch(tmp_path, enrichment=p.reader)
    try:
        version = p.reader.version()
        first = turn(service, p.owner, 1)
        assert first["claims"][0]["provenance"] == {"source_kind": "frozen"}
        provenance = [row["provenance"] for row in first["claims"][1:]]
        assert {(row["source_type"], row["attribution_type"], row["doc_id"], row["kb_version"]) for row in provenance} == {
            ("curated_qa_enrichment", "direct_author", "enrichment-" + a["id"], 1),
            ("approved_new_source", "editorial_supervision", "enrichment-" + b["id"], 1),
        }
        assert "غیرمجاز" not in repr(provider.call_args_list)
        assert turn(service, p.owner, 2)["claims"] == first["claims"]
        assert worker.call_count == 1
        with owner_connection(p.owner) as conn:
            editorial.manage(conn, "rollback", a["id"])
        assert p.reader.version() != version
        assert any(point["payload"]["doc_id"] == "enrichment-" + a["id"] for point in p.backend.points.values())
        after = turn(service, p.owner, 3)
        assert worker.call_count == 2
        assert CURATED not in after["answer_markdown"]
        assert len(after["claims"]) == 2
    finally:
        service.close()


def test_index_outage_and_rollback_during_generation(publications, tmp_path, monkeypatch):
    p = publications
    item = p.create(through=("review", "approve", "publish"), sync=True)
    service, worker, provider = build_dispatch(tmp_path, enrichment=p.reader)
    try:
        original = p.backend.search
        monkeypatch.setattr(p.backend, "search", Mock(side_effect=IndexUnavailable("synthetic private detail")))
        assert turn(service, p.owner, 1)["answer_markdown"] == FROZEN
        assert worker.call_count == 1
        monkeypatch.setattr(p.backend, "search", original)

        def rollback(*args):
            if provider.call_count == 2:
                with owner_connection(p.owner) as conn:
                    editorial.manage(conn, "rollback", item["id"])
        provider.side_effect = rollback
        assert turn(service, p.owner, 2)["answer_markdown"] == FROZEN
        assert provider.call_count == 3  # enriched generation followed by Frozen-only recovery
    finally:
        service.close()


def test_qdrant_read_queries_only_sparse_public_terms():
    def handle(request):
        assert request.method == "POST"
        assert request.url.path.endswith("/collections/phase4_enrichment_fixture/points/query")
        payload = json.loads(request.content)
        assert payload["using"] == "text"
        assert payload["with_payload"] == ["doc_id", "kb_version", "chunk_index"]
        assert payload["with_vector"] is False
        return httpx.Response(200, json={"status": "ok", "result": {"points": []}})

    backend = QdrantEnrichmentBackend("https://qdrant.test", "phase4_enrichment_fixture",
                                      transport=httpx.MockTransport(handle))
    assert DualSourceRetrievalAdapter(backend, Mock()).search(QUESTION + " رشته_خصوصی_ساختگی") == []


def test_hybrid_public_miss_private_hit_and_meter(standalone_client, tmp_path):
    client, headers, db = standalone_client
    for subject, income, expenses in (("owner_a", 10, 30), ("owner_b", 50, 20)):
        auth = headers(subject)
        profile(client, auth, income=income, expenses=expenses, installments=0, reserve=10)
        assert client.put("/v1/profile/memory", headers=auth,
                          json={"primary_concern": f"یادداشت خصوصی {subject}"}).status_code == 200
    a, b = owner_id(db, "owner_a"), owner_id(db, "owner_b")

    def live(payload, timeout):
        assert payload["max_tokens"] == 40 and timeout == 3
        private = json.loads(payload["messages"][1]["content"])
        response = lambda: {"usage": {"total_tokens": 17},
                            "choices": [{"message": {"content": json.dumps({"focus": private["options"][0]})}}]}
        return metered_call("hybrid_personalization", payload, response)["choices"][0]["message"]["content"]

    model = Mock(side_effect=live)
    service, worker, provider = build_dispatch(tmp_path, personalizer=GatewayPersonalizationAdapter("fixture", model))
    try:
        raw_exchange = worker.side_effect

        def delayed_exchange(*args):
            sleep(0.08)
            return raw_exchange(*args)
        worker.side_effect = delayed_exchange
        started = perf_counter()
        first = turn(service, a, 1, personalized=True)
        cold_ms = round(1000 * (perf_counter() - started))
        assert worker.call_count == 1
        assert first["ui_cards"] and first["chat_actions"] and first["positioning_question"]
        worker.reset_mock()
        started = perf_counter()
        second = turn(service, b, 2, personalized=True)
        hit_ms = round(1000 * (perf_counter() - started))
        print(f"G4_FIXTURE cold_ms={cold_ms} private_hit_ms={hit_ms} hit_worker_calls={worker.call_count}")
        worker.assert_not_called()
        assert first["answer_markdown"] != second["answer_markdown"]
        assert first["claims"] == second["claims"]
        assert model.call_count == 2
        assert "owner_a" in str(model.call_args_list[0]) and "owner_a" not in str(model.call_args_list[1])
        assert "owner_b" not in str(provider.call_args_list) and "owner_a" not in str(provider.call_args_list)
        assert provider.call_args.args[1] == ()
        with sqlite3.connect(service.cache.path) as sqlite:
            stored = sqlite.execute("SELECT payload FROM response_cache").fetchall()
        assert stored and all(json.loads(row[0])["answer_markdown"] == FROZEN for row in stored)
        assert all("owner_a" not in row[0] and "owner_b" not in row[0] for row in stored)
        assert db.execute("""SELECT count(*) FROM coach_l1.usage_events
                             WHERE owner_id=%s AND event_key LIKE 'llm:hybrid_personalization:%%'""", (b,)).fetchone() == (1,)

        # Both malformed citations and transport timeouts fail back to the same public base.
        for number, failure in ((3, '{"focus":"reserve","claims":[]}'), (4, TimeoutError())):
            model.side_effect = failure if isinstance(failure, Exception) else lambda *_: failure
            safe = turn(service, b, number, personalized=True)
            assert safe["answer_markdown"] == FROZEN and safe["claims"] == second["claims"]
            assert safe["ui_cards"]
        worker.assert_not_called()

        # An enabled private-document preference is contextual even when no document is selected.
        with owner_connection(b) as conn:
            from src.phase4.assessments.personalization import save_preferences
            save_preferences(conn, b, {"answer_style": "standard", "profile_enabled": True, "documents_enabled": True})
        turn(service, b, 5, personalized=True)
        turn(service, a, 6, personalized=True, turns=({"question": "بودجه چیست؟", "answer": "پاسخ خصوصی"},))
        turn(service, a, 7, personalized=True, question="اگر صندوق اضطراری کافی نباشد چه؟")
        assert worker.call_count >= 3
        assert model.call_count == 4
    finally:
        service.close()
