import json
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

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
    assert MIGRATIONS[-1] == "035_phase4_enrichment_and_qa_bank.sql"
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


def test_generator_offline_and_remote(monkeypatch):
    for suffix in ("URL", "KEY", "MODEL"):
        monkeypatch.delenv("PHASE4_ENRICHMENT_LLM_" + suffix, raising=False)
    remote = MagicMock()
    monkeypatch.setattr(draft_generator, "urlopen", remote)
    assert draft_generator.generate("Budget")["mode"] == "offline"
    remote.assert_not_called()
    for suffix, value in (("URL", "https://example.invalid"), ("KEY", "test-only"), ("MODEL", "mock")):
        monkeypatch.setenv("PHASE4_ENRICHMENT_LLM_" + suffix, value)
    remote.return_value.__enter__.return_value.read.return_value = json.dumps({
        "choices": [{"message": {"content": "Draft response"}}],
    }).encode()
    assert draft_generator.generate("Budget") == {
        "mode": "generated", "status": "draft", "content": "Draft response",
    }
    remote.side_effect = OSError()
    assert draft_generator.generate("Budget")["mode"] == "offline"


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
