import json
from contextlib import contextmanager
from types import SimpleNamespace
import httpx

import pytest

from src.phase4.enrichment import draft_generator, service
from src.phase4.release.migrations import MIGRATIONS, run_migrations
from test_slice8_release_pack import _BASELINE, postgres


@pytest.fixture
def database(postgres):
    postgres.execute(_BASELINE)
    run_migrations(postgres)
    postgres.execute("""
        INSERT INTO auth_l1.owners VALUES ('doctor'), ('administrator');
        INSERT INTO coach_l1.organizations(name,slug) VALUES ('Review','review');
        INSERT INTO coach_l1.organization_members(org_id,user_id,role)
        SELECT id,'doctor','specialist' FROM coach_l1.organizations;
        INSERT INTO coach_l1.organization_members(org_id,user_id,role)
        SELECT id,'administrator','admin' FROM coach_l1.organizations;
        SET ROLE history_app;
    """)
    yield postgres


def actor(conn, owner):
    conn.execute("SELECT set_config('app.owner_id',%s,false)", (owner,))


def test_scientific_gate_and_bank(database):
    conn = database
    assert "035_phase4_enrichment_and_qa_bank.sql" in MIGRATIONS
    actor(conn, "owner-one")
    for table in ("unanswered_questions_queue", "enrichment_drafts"):
        assert conn.execute(
            "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=%s::regclass",
            ("coach_l1." + table,),
        ).fetchone() == (True, True)
        with pytest.raises(Exception):
            conn.execute("SELECT * FROM coach_l1." + table)
    with pytest.raises(service.EnrichmentError) as forbidden:
        service.manage(conn, "list")
    assert forbidden.value.status == 403
    conn.execute("SELECT coach_l1.enrichment_enqueue(%s)", ("private arbitrary input",))
    actor(conn, "doctor")
    queue = service.manage(conn, "queue")
    assert len(queue) == 1 and "private" not in str(queue)
    service.manage(conn, "queue_status", queue[0]["id"], {"status": "handled"})
    common = {"question": "Budget question", "content": "Budget answer", "source_title": "Source",
              "credit_role": "direct_author", "queue_id": queue[0]["id"]}
    answer = service.manage(conn, "create", payload={**common, "kind": "approved_answer"})
    source = service.manage(conn, "create", payload={
        **common, "kind": "new_source", "credit_role": "editorial_supervision",
    })
    for draft in (answer, source):
        identifier = draft["id"]
        assert service.bank(conn, {})["items"] == []
        with pytest.raises(service.EnrichmentError) as conflict:
            service.manage(conn, "publish", identifier)
        assert conflict.value.status == 409
        service.manage(conn, "review", identifier)
        with pytest.raises(service.EnrichmentError):
            service.manage(conn, "publish", identifier)
        actor(conn, "owner-one")
        with pytest.raises(service.EnrichmentError):
            service.manage(conn, "approve", identifier)
        actor(conn, "administrator")
        service.manage(conn, "approve", identifier)
        with pytest.raises(service.EnrichmentError):
            service.manage(conn, "edit", identifier, {"content": "changed"})
        published = service.manage(conn, "publish", identifier)
        assert published["reindex"]["operation"] == "upsert"
        assert published["reindex"]["document"]["credit_role"] == draft["credit_role"]
        actor(conn, "owner-one")
        items = service.bank(conn, {"q": "budget", "limit": "1"})["items"]
        assert len(items) == (1 if draft["kind"] == "approved_answer" else 0)
        assert service.bank(conn, {"q": "missing"})["items"] == []
        assert service.bank(conn, {"offset": "1"})["items"] == []
        actor(conn, "doctor")
        rollback = service.manage(conn, "rollback", identifier)
        assert rollback["reindex"]["operation"] == "delete"
        assert rollback["reindex"]["revision"] > published["reindex"]["revision"]
        assert service.manage(conn, "export", identifier)["reindex"] == rollback["reindex"]
        assert service.bank(conn, {})["items"] == []


def test_generator_offline_and_remote(database, monkeypatch):
    from src.phase4.billing.meter import connection_meter, meter_context
    from src.phase4.billing import service as billing

    for suffix in ("URL", "KEY", "MODEL", "TIMEOUT"):
        monkeypatch.delenv("PHASE4_ENRICHMENT_LLM_" + suffix, raising=False)
    calls = []

    def remote(request):
        calls.append(request)
        assert request.headers["Authorization"] == "Bearer test-only"
        assert json.loads(request.content)["model"] == "mock"
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "Draft response"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
        })

    transport = httpx.MockTransport(remote)
    assert draft_generator.generate("Budget", transport=transport)["mode"] == "offline"
    assert not calls
    for suffix, value in (("URL", "https://example.invalid/v1/chat/completions"), ("KEY", "test-only"), ("MODEL", "mock"), ("TIMEOUT", "3")):
        monkeypatch.setenv("PHASE4_ENRICHMENT_LLM_" + suffix, value)
    actor(database, "administrator")
    before = billing.state(database)["tokens"]
    with meter_context(connection_meter(database, "slice-d")):
        assert draft_generator.generate("Budget", transport=transport) == {
            "mode": "generated", "status": "draft", "content": "Draft response",
        }
    assert len(calls) == 1
    assert billing.state(database)["tokens"] == before + 20
    assert service.manage(database, "list") == []
    for exc, error in ((httpx.ConnectError("secret"), "MODEL_UNAVAILABLE"),
                       (httpx.ReadTimeout("secret"), "MODEL_TIMEOUT")):
        def fail(_):
            raise exc
        result = draft_generator.generate("Budget", transport=httpx.MockTransport(fail))
        assert result["error"] == error and result["content"] == "" and "secret" not in str(result)
    for response, error in ((httpx.Response(503), "MODEL_HTTP_ERROR"),
                            (httpx.Response(200, content=b"invalid"), "MODEL_RESPONSE_INVALID")):
        result = draft_generator.generate("Budget", transport=httpx.MockTransport(lambda _: response))
        assert result["error"] == error and result["mode"] == "offline"


def test_hook_does_not_transfer_private_text():
    calls = []

    @contextmanager
    def connect():
        yield SimpleNamespace(execute=lambda sql, params: calls.append(params))

    hook = service.KnowledgeGapHook(connect)
    hook.capture({"outcome": "ANSWER"}, "private")
    hook.capture({"outcome": "NO_ANSWER"}, "my private details 12345 budget")
    hook.pending.join()
    assert calls == [("budget",)]


def test_signed_router_mount_contract(monkeypatch):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient
    from apps.api.routers.enrichment import build_enrichment_router

    class AuthenticationError(Exception):
        pass

    def signed(request, raw, path, action):
        assert request.scope["raw_path"] == path
        if request.headers.get("x-test-signature") != "valid":
            raise AuthenticationError()
        return None, action({"conn": object()})

    def manage(conn, operation, identifier=None, payload=None):
        if operation != "access":
            raise service.EnrichmentError(403, "FORBIDDEN")

    monkeypatch.setattr(service, "manage", manage)
    monkeypatch.setattr(service, "bank", lambda conn, query: {"items": [], **query})
    monkeypatch.setattr(draft_generator, "generate", lambda question: {"status": "draft", "content": question})
    app = FastAPI()
    app.include_router(build_enrichment_router(
        signed, (AuthenticationError,), lambda exc: JSONResponse({"error": "AUTH_REQUIRED"}, 401),
    ))
    client = TestClient(app)
    assert client.get("/v1/qa-bank").status_code == 401
    headers = {"x-test-signature": "valid"}
    assert client.get("/v1/qa-bank?q=budget", headers=headers).json() == {"items": [], "q": "budget"}
    assert client.get("/v1/qa-bank?q=a&q=b", headers=headers).status_code == 422
    assert client.get("/v1/admin/enrichment/queue", headers=headers).status_code == 403
    response = client.post("/v1/admin/enrichment/generate", json={"question": "Budget"}, headers=headers)
    assert response.json() == {"status": "draft", "content": "Budget"}


def test_reindex_publication_rollback_and_replay(database):
    from src.phase4.enrichment import reindex

    conn = database
    backend = reindex.InMemoryEnrichmentBackend()
    actor(conn, "administrator")
    assert reindex.list_sync(conn) == []
    for kind, credit, content in (
        ("approved_answer", "direct_author", "A public educational answer."),
        ("new_source", "editorial_supervision", "متن آموزشی بودجه و پس انداز. " * 200),
    ):
        draft = service.manage(conn, "create", payload={
            "kind": kind, "credit_role": credit, "question": "Public question", "source_title": "Source", "content": content,
        })
        ident = draft["id"]
        for operation in ("review", "approve", "publish"):
            with pytest.raises(service.EnrichmentError):
                reindex.sync_item(conn, ident, backend)
            assert all(p["payload"]["doc_id"] != "enrichment-" + ident for p in backend.points.values())
            service.manage(conn, operation, ident)
        row = next(item for item in reindex.list_sync(conn) if item["id"] == ident)
        assert row["sync_status"] == "pending_sync"
        assert reindex.sync_item(conn, ident, backend)["sync_status"] == "synced"
        points = dict(backend.points)
        assert reindex.sync_item(conn, ident, backend)["sync_status"] == "synced"
        assert backend.points == points
        assert len(points) > 1 if kind == "new_source" else len(points) == 1
        for point in points.values():
            payload = point["payload"]
            assert payload["source_type"] == kind and payload["attribution_type"] == credit
            assert payload["published_at"] and payload["kb_version"] == 1
            assert payload["doc_id"] == "enrichment-" + ident
            assert "owner_id" not in payload and "approved_by" not in payload
        actor(conn, "doctor")
        with pytest.raises(service.EnrichmentError) as forbidden:
            reindex.sync_item(conn, ident, backend)
        assert forbidden.value.status == 403
        service.manage(conn, "rollback", ident)
        assert service.bank(conn, {})["items"] == []
        actor(conn, "administrator")
        assert reindex.sync_item(conn, ident, backend)["sync_status"] == "synced"
        assert backend.points == {}
        reindex.sync_item(conn, ident, backend)
        assert backend.points == {}


def test_sync_failure_recovery_and_quarantined_private_text(database):
    from src.phase4.enrichment import reindex

    class Unavailable(reindex.InMemoryEnrichmentBackend):
        def replace(self, *args):
            raise reindex.IndexUnavailable("private provider response")

    actor(database, "administrator")
    def publish(content):
        item = service.manage(database, "create", payload={
            "kind": "new_source", "credit_role": "direct_author", "question": "Public question",
            "source_title": "Source", "content": content,
        })
        for operation in ("review", "approve", "publish"):
            service.manage(database, operation, item["id"])
        return item["id"]

    ident = publish("Public educational content")
    failure = reindex.sync_item(database, ident, Unavailable())
    assert failure["sync_status"] == "sync_failed" and failure["sync_error"] == "INDEX_UNAVAILABLE"
    assert "private" not in str(failure)
    backend = reindex.InMemoryEnrichmentBackend()
    assert reindex.sync_item(database, ident, backend)["sync_status"] == "synced"
    private = publish("اطلاعات تماس private@example.invalid")
    before = dict(backend.points)
    result = reindex.sync_item(database, private, backend)
    assert result["sync_error"] == "UNSAFE_CONTENT" and backend.points == before


def test_qdrant_rest_collection_and_versioned_delete(database):
    from src.phase4.enrichment import reindex

    requests = []
    def handler(request):
        body = json.loads(request.content) if request.content else None
        requests.append((request.method, request.url.path, body))
        assert request.url.path.startswith("/collections/phase4_enrichment_test")
        if request.method == "GET":
            return httpx.Response(200, json={"status": "ok", "result": {
                "config": {"params": {"vectors": {}, "sparse_vectors": {"text": {}}}}}})
        return httpx.Response(200, json={"status": "ok", "result": {"status": "completed"}})

    with pytest.raises(reindex.IndexUnavailable):
        reindex.QdrantEnrichmentBackend("https://qdrant.invalid", "frozen")
    backend = reindex.QdrantEnrichmentBackend("https://qdrant.invalid", "phase4_enrichment_test",
                                               transport=httpx.MockTransport(handler))
    actor(database, "administrator")
    item = service.manage(database, "create", payload={
        "kind": "approved_answer", "credit_role": "direct_author",
        "question": "Budget question", "source_title": "Source", "content": "Public answer",
    })
    for operation in ("review", "approve", "publish"):
        service.manage(database, operation, item["id"])
    reindex.sync_item(database, item["id"], backend)
    upsert = requests[1][2]["points"][0]
    assert upsert["vector"]["text"]["indices"]
    assert requests[2][2]["filter"]["must_not"] == [{"key": "kb_version", "match": {"value": 1}}]
    service.manage(database, "rollback", item["id"])
    reindex.sync_item(database, item["id"], backend)
    assert requests[-1][2] == {"filter": {"must": [{"key": "doc_id", "match": {"value": "enrichment-" + item["id"]}}]}}


def test_signed_sync_api_admin_only(database, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from apps.api.routers.enrichment import build_enrichment_router
    from src.phase4.enrichment import reindex

    backend = reindex.InMemoryEnrichmentBackend()
    monkeypatch.setattr(reindex, "configured_backend", lambda: backend)

    def signed(request, raw, path, action):
        assert request.scope["raw_path"] == path
        with database.transaction():
            actor(database, request.headers["x-actor"])
            return None, action({"conn": database})

    app = FastAPI()
    app.include_router(build_enrichment_router(signed, (), lambda _: None))
    actor(database, "administrator")
    draft = service.manage(database, "create", payload={
        "kind": "approved_answer", "credit_role": "direct_author", "question": "Public Q",
        "source_title": "Source", "content": "Public answer",
    })
    for operation in ("review", "approve", "publish"):
        service.manage(database, operation, draft["id"])
    path = "/v1/admin/enrichment/drafts/" + draft["id"]
    with TestClient(app) as client:
        assert client.get("/v1/admin/enrichment/index-sync", headers={"x-actor": "doctor"}).status_code == 403
        assert client.post(path + "/sync", headers={"x-actor": "doctor"}).status_code == 403
        admin = {"x-actor": "administrator"}
        listing = client.get("/v1/admin/enrichment/index-sync?offset=0", headers=admin)
        assert listing.status_code == 200 and listing.json()[0]["sync_status"] == "pending_sync"
        assert client.post(path + "/sync", headers=admin).json()["sync_status"] == "synced"
        assert backend.points
        assert client.post(path + "/unpublish", headers=admin).json()["sync_status"] == "pending_sync"
        assert client.post(path + "/sync", headers=admin).json()["sync_status"] == "synced"
        assert backend.points == {}
