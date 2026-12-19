from uuid import uuid4

import pytest
from psycopg.rows import dict_row

from src.phase4.billing import service
from src.phase4.release.migrations import MIGRATIONS, run_migrations
from src.phase4.support.service import tickets
from test_slice8_release_pack import _BASELINE, postgres


@pytest.fixture
def database(postgres, monkeypatch):
    monkeypatch.delenv("PHASE4_PAYMENT_MERCHANT_CODE", raising=False)
    postgres.execute(_BASELINE)
    run_migrations(postgres)
    postgres.execute("""
        INSERT INTO auth_l1.owners VALUES ('owner-two'), ('administrator');
        INSERT INTO coach_l1.organizations(name,slug) VALUES ('Admin','admin');
        INSERT INTO coach_l1.organization_members(org_id,user_id,role)
          SELECT id,'administrator','admin' FROM coach_l1.organizations;
        SET ROLE history_app;
    """)
    postgres.row_factory = dict_row
    return postgres


def actor(conn, owner):
    conn.execute("SELECT set_config('app.owner_id',%s,false)", (owner,))


def test_rls_meter_and_plan_limits(database):
    conn = database
    actor(conn, "owner-one")
    assert MIGRATIONS[-1] == "038_phase4_metering_and_payment_provider.sql"
    assert len(service.state(conn, "plans")) == 5
    for table in ("subscription_plans", "owner_subscriptions", "usage_meters", "usage_events", "payment_orders", "support_tickets"):
        flags = conn.execute("SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=%s::regclass",
                             ("coach_l1." + table,)).fetchone()
        assert all(flags.values())
        with pytest.raises(Exception):
            conn.execute("SELECT * FROM coach_l1." + table)
    with pytest.raises(service.BillingError) as forbidden:
        service.update_plan(conn, "basic", {"question_limit": 2})
    assert forbidden.value.status == 403
    actor(conn, "administrator")
    service.update_plan(conn, "basic", {"question_limit": 2, "token_limit": 10})
    actor(conn, "owner-one")
    assert service.check_usage(conn, questions=2, tokens=10)["questions"] == 0
    assert service.consume_usage(conn, "first", questions=1, tokens=5)["tokens"] == 5
    assert service.consume_usage(conn, "first", questions=1, tokens=5)["replayed"]
    with pytest.raises(service.BillingError):
        service.consume_usage(conn, "first", questions=2, tokens=5)
    assert service.consume_usage(conn, "second", questions=1, tokens=5)["questions"] == 2
    with pytest.raises(service.PlanQuotaExceeded) as quota:
        service.consume_usage(conn, "third", questions=1)
    assert quota.value.code == "PLAN_QUOTA_EXCEEDED"
    assert quota.value.details["questions"] == 2
    service.record_observed_tokens(conn, "attempt", 3)
    assert service.state(conn)["tokens"] == 13
    with pytest.raises(service.PlanQuotaExceeded):
        service.check_usage(conn, tokens=1)
    actor(conn, "owner-two")
    assert service.state(conn)["questions"] == service.state(conn)["tokens"] == 0


def test_sandbox_payment_idempotency_and_owner_upgrade(database, monkeypatch):
    monkeypatch.delenv("PHASE4_PAYMENT_MERCHANT_CODE", raising=False)
    conn = database
    actor(conn, "owner-one")
    service.consume_usage(conn, "existing", questions=1, tokens=3)
    payload = {"request_key": str(uuid4()), "plan_code": "education"}
    with conn.transaction():
        order = service.start_payment(conn, "owner-one", payload)
    assert order["status"] == "pending" and order["mode"] == "sandbox"
    assert service.start_payment(conn, "owner-one", payload)["id"] == order["id"]
    actor(conn, "owner-two")
    with pytest.raises(service.BillingError) as missing:
        service.verify_payment(conn, order["id"], {"authority": order["authority"]})
    assert missing.value.status == 404
    assert service.list_orders(conn) == []
    actor(conn, "owner-one")
    with pytest.raises(service.BillingError):
        service.verify_payment(conn, order["id"], {"authority": "incorrect"})
    with conn.transaction():
        verified = service.verify_payment(conn, order["id"], {"authority": order["authority"]})
    assert verified["status"] == "verified"
    assert service.verify_payment(conn, order["id"], {"authority": order["authority"]}) == verified
    current = service.state(conn)
    assert current["plan"]["code"] == "education" and current["questions"] == 1 and current["tokens"] == 3
    for outcome in ("failed", "cancelled"):
        with conn.transaction():
            pending = service.start_payment(conn, "owner-one", {"request_key": str(uuid4()), "plan_code": "professional"})
            finished = service.verify_payment(conn, pending["id"], {"authority": pending["authority"], "outcome": outcome})
        assert finished["status"] == outcome
        assert service.state(conn)["plan"]["code"] == "education"
    actor(conn, "owner-two")
    assert service.state(conn)["plan"]["code"] == "basic"
    actor(conn, "owner-one")
    monkeypatch.setenv("PHASE4_PAYMENT_MERCHANT_CODE", "test-only-configured")
    assert service.state(conn)["plan"]["code"] == "basic"
    monkeypatch.delenv("PHASE4_PAYMENT_MERCHANT_CODE")
    assert service.state(conn)["plan"]["code"] == "education"


def test_ticket_owner_admin_and_status(database):
    conn = database
    actor(conn, "owner-one")
    payload = {"subject": "پشتیبانی", "category": "billing", "message": "پیگیری پرداخت"}
    item = tickets(conn, "create", payload=payload)
    assert item["status"] == "open"
    assert tickets(conn, "get", item["id"])["message"] == payload["message"]
    edited = tickets(conn, "edit", item["id"], {**payload, "message": "پیگیری وضعیت"})
    assert edited["message"] == "پیگیری وضعیت"
    assert len(tickets(conn, "list")) == 1
    with pytest.raises(service.BillingError):
        tickets(conn, "admin_list")
    actor(conn, "owner-two")
    assert tickets(conn, "list") == []
    with pytest.raises(service.BillingError):
        tickets(conn, "get", item["id"])
    with pytest.raises(service.BillingError):
        tickets(conn, "respond", item["id"], {"status": "resolved", "response": "پاسخ"})
    actor(conn, "administrator")
    assert tickets(conn, "admin_list")[0]["id"] == item["id"]
    tickets(conn, "respond", item["id"], {"status": "in_progress", "response": "در حال بررسی"})
    tickets(conn, "respond", item["id"], {"status": "resolved", "response": "انجام شد"})
    actor(conn, "owner-one")
    assert tickets(conn, "get", item["id"])["response"] == "انجام شد"
    with pytest.raises(service.BillingError):
        tickets(conn, "edit", item["id"], payload)


def test_concurrent_usage_and_exact_provider_metadata(database, tmp_path):
    import json
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from types import SimpleNamespace
    import psycopg

    conn = database
    actor(conn, "administrator")
    service.update_plan(conn, "basic", {"question_limit": 1})
    barrier = Barrier(2)

    def consume(key):
        with psycopg.connect(conn.info.dsn, autocommit=True, row_factory=dict_row) as independent:
            independent.execute("SET ROLE history_app")
            actor(independent, "owner-one")
            barrier.wait(timeout=5)
            try:
                service.consume_usage(independent, key, questions=1)
                return True
            except service.PlanQuotaExceeded:
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(consume, ["one", "two"])) == [False, True]
    actor(conn, "owner-one")
    assert service.state(conn)["questions"] == 1
    store = SimpleNamespace(path=tmp_path / "answers.sqlite")
    binding = SimpleNamespace(owner_user_id="owner-one", resolved_conversation_id="conversation", attempt_id="attempt")
    with sqlite3.connect(store.path) as sqlite:
        sqlite.execute("CREATE TABLE answers(owner text,conversation text,message text,attempt text,metadata text)")
        sqlite.execute("INSERT INTO answers VALUES(?,?,?,?,?)",
                       ("owner-one", "conversation", "message", "attempt", json.dumps({"usage": {"total_tokens": 23}})))
    assert service.observed_token_count(store, binding, "message") == 23
    service.record_observed_tokens(conn, "attempt", 23)
    service.record_observed_tokens(conn, "attempt", 23)
    assert service.state(conn)["tokens"] == 23
    with sqlite3.connect(store.path) as sqlite:
        sqlite.execute("UPDATE answers SET metadata=?", (json.dumps({"usage": {"total_tokens": 23}, "cache_hit": True}),))
    assert service.observed_token_count(store, binding, "message") is None


def test_signed_billing_and_support_routes(database):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient
    from apps.api.routers.billing import build_billing_router
    from apps.api.routers.support import build_support_router

    conn = database

    class Denied(Exception):
        pass

    def signed(request, raw, expected, action):
        assert request.scope["raw_path"] == expected
        owner = request.headers.get("x-test-owner")
        if not owner:
            raise Denied()
        with conn.transaction():
            actor(conn, owner)
            return None, action({"owner": owner, "conn": conn})

    def error(exc):
        return JSONResponse({"error": "AUTH_REQUIRED"}, 401)

    app = FastAPI()
    app.include_router(build_billing_router(signed, (Denied,), error))
    app.include_router(build_support_router(signed, (Denied,), error))
    with TestClient(app) as client:
        user = {"x-test-owner": "owner-one"}
        admin = {"x-test-owner": "administrator"}
        assert client.get("/v1/billing/plans").status_code == 401
        assert len(client.get("/v1/billing/plans", headers=user).json()) == 5
        assert client.patch("/v1/admin/billing/plans/basic", headers=user, json={"question_limit": 5}).status_code == 403
        assert client.patch("/v1/admin/billing/plans/basic", headers=admin, json={"question_limit": 5}).status_code == 200
        order = client.post("/v1/billing/payments", headers=user, json={
            "request_key": str(uuid4()), "plan_code": "education",
        })
        assert order.status_code == 201
        order = order.json()
        confirmed = client.post("/v1/billing/payments/"+order["id"]+"/callback", headers=user,
                                json={"authority": order["authority"]})
        assert confirmed.json()["status"] == "verified"
        assert client.get("/v1/billing/usage", headers=user).json()["plan"]["code"] == "education"
        ticket = client.post("/v1/support/tickets", headers=user, json={
            "subject": "پشتیبانی", "category": "account", "message": "پیگیری",
        })
        assert ticket.status_code == 201
        ident = ticket.json()["id"]
        assert client.get("/v1/admin/support/tickets", headers=user).status_code == 403
        assert client.post("/v1/admin/support/tickets/"+ident+"/response", headers=admin, json={
            "status": "resolved", "response": "پاسخ",
        }).status_code == 200
        assert client.get("/v1/support/tickets/"+ident, headers=user).json()["status"] == "resolved"


def test_c_meter_provider_formats_and_replay(database):
    from src.phase4.billing.meter import connection_meter, meter_context, metered_call

    actor(database, "owner-one")
    for _ in range(2):
        with meter_context(connection_meter(database, "attempt-c")):
            for stage in ("router", "relevance", "answer", "repair"):
                result = {"usage": {"prompt_tokens": 10, "completion_tokens": 5}} if stage in ("router", "answer") else {
                    "usageMetadata": {"totalTokenCount": 20}}
                assert metered_call(stage, {}, lambda: result) == result
            metered_call("vision", {"prompt": "hello"}, lambda: {"text": "world"})
    current = service.state(database)
    from src.phase4.billing.meter import token_count
    estimate, estimated = token_count({"text": "world"}, {"prompt": "hello"})
    assert estimated and current["tokens"] == 70 + estimate
    database.execute("RESET ROLE")
    entries = database.execute("SELECT event_key,estimated FROM coach_l1.usage_events WHERE owner_id='owner-one'").fetchall()
    assert len(entries) == 5 and sum(entry["estimated"] for entry in entries) == 1
    database.execute("SET ROLE history_app")
    actor(database, "administrator")
    service.update_plan(database, "basic", {"token_limit": current["tokens"]})
    actor(database, "owner-one")
    with meter_context(connection_meter(database, "blocked")), pytest.raises(service.PlanQuotaExceeded) as exc:
        metered_call("router", {}, lambda: pytest.fail("quota must prevent transport"))
    assert exc.value.status == 429


@pytest.mark.parametrize("sandbox", [True, False])
@pytest.mark.parametrize("verification_code", [100, 101])
def test_c_zarinpal(database, sandbox, verification_code):
    import httpx
    from src.phase4.billing.gateway import ZarinpalGateway
    calls = []

    def transport(request):
        import json
        body = json.loads(request.content)
        calls.append(body)
        assert request.url.host == ("sandbox.zarinpal.com" if sandbox else "payment.zarinpal.com")
        assert body["amount"] == 100000
        if request.url.path.endswith("request.json"):
            assert body["currency"] == "IRT"
            return httpx.Response(200, json={"data": {"code": 100, "authority": "A123"}})
        assert body["authority"] == "A123"
        return httpx.Response(200, json={"data": {"code": verification_code, "ref_id": 12345}})

    adapter = ZarinpalGateway("synthetic", "https://example.invalid/callback", sandbox=sandbox,
                              transport=httpx.MockTransport(transport))
    actor(database, "owner-one")
    order = service.start_payment(database, "owner-one", {"request_key": str(uuid4()), "plan_code": "education"}, adapter)
    actor(database, "owner-two")
    with pytest.raises(service.BillingError):
        service.verify_payment(database, order["id"], {"authority": "A123"}, adapter)
    actor(database, "owner-one")
    with pytest.raises(ValueError):
        service.verify_payment(database, order["id"], {"authority": "A123", "amount": 1}, adapter)
    result = service.verify_payment(database, order["id"], {"authority": "A123"}, adapter)
    assert result["verification_reference"] == "12345"
    assert result == service.verify_payment(database, order["id"], {"authority": "A123"}, adapter)
    assert len(calls) == 2
    assert service.state(database)["plan"]["code"] == ("education" if sandbox else "basic")


def test_c_generation_decoder_and_router_transport_are_metered(database, monkeypatch):
    from unittest.mock import MagicMock
    from src.phase3.rag_runtime.provider_generation import decode_provider_completion, metered_generation
    from src.phase4.billing.meter import connection_meter, meter_context
    from src.phase4.orchestrator.router import gateway_transport, request

    actor(database, "owner-one")
    opener = MagicMock()
    opener.open.return_value.__enter__.return_value.read.return_value = b'{"usage":{"total_tokens":12},"choices":[{"message":{"content":"ok"}}]}'
    monkeypatch.setattr(request, "build_opener", lambda *args: opener)
    with meter_context(connection_meter(database, "transport")):
        assert gateway_transport("https://example.invalid", "synthetic")({}, 1) == "ok"
        assert gateway_transport("https://example.invalid", "synthetic", "relevance")({}, 1) == "ok"
        for stage in ("answer", "repair"):
            with metered_generation(stage, {}, ()) as (begin, payload):
                begin()
                decode_provider_completion(b'{"usageMetadata":{"totalTokenCount":15},"choices":[{"message":{}}]}')
    assert service.state(database)["tokens"] == 54


def test_c_zarinpal_cancel_and_failure(database):
    import httpx
    from src.phase4.billing.gateway import ZarinpalGateway
    calls = []

    def transport(request):
        calls.append(request)
        if request.url.path.endswith("request.json"):
            return httpx.Response(200, json={"data": {"code": 100, "authority": "A" + str(len(calls))}})
        return httpx.Response(422, json={"errors": {"code": -51}})

    adapter = ZarinpalGateway("synthetic", "https://example.invalid/callback", sandbox=True,
                              transport=httpx.MockTransport(transport))
    actor(database, "owner-one")
    for status, expected in (("NOK", "cancelled"), ("OK", "failed")):
        order = service.start_payment(database, "owner-one", {"request_key": str(uuid4()), "plan_code": "education"}, adapter)
        result = service.verify_payment(database, order["id"], {"authority": order["authority"], "Status": status}, adapter)
        assert result["status"] == expected
        assert service.state(database)["plan"]["code"] == "basic"
    assert len(calls) == 3
