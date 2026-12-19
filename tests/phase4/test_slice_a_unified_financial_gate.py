"""One-call extraction, durable owner-scoped gate and API/preview adapters."""
from contextlib import nullcontext
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from psycopg.rows import dict_row
from fastapi.testclient import TestClient

from src.phase4.orchestrator.router import Orchestrator
from src.phase4.orchestrator.understanding import DeterministicTurnUnderstandingProvider, claim_to_event
from src.phase4.profile.service import latest_snapshot, save_snapshot
from src.phase4.release.migrations import run_migrations
from test_slice10_assessment_packs import database


CASES = [
    ("درامد صد میلیون هست", 1, None),
    ("درآمدم صد میلیون هست", 1, None),
    ("ببین بدهی من صد میلیونه ۴۰ میلیون لازم دارم هزینه‌های اصلی من سی میلیون هست و درآمدم هم سی میلیون", 4, None),
    ("درآمدم صد میلیون هست، چطور بودجه‌بندی کنم؟", 1, "چطور بودجه‌بندی کنم؟"),
    ("درامد صد میلیونه چجوری بودجه بندی کنم؟", 1, "چجوری بودجه بندی کنم؟"),
    ("فرض کن درآمدم صد میلیون باشه، چطور تقسیمش کنم؟", 0, None),
]


@pytest.mark.parametrize("question,count,advisory", CASES)
def test_offline_claims(question, count, advisory):
    decision = DeterministicTurnUnderstandingProvider().route(question)
    assert len(decision.financial_claims) == count
    assert decision.advisory_query == advisory
    if count == 1:
        assert claim_to_event(decision.financial_claims[0]).amount == 100_000_000


@pytest.mark.parametrize("failure", [False, TimeoutError(), "invalid JSON"])
def test_one_call_and_fail_safe(failure):
    doc = {"action": "CALL_RAG", "intent": "FINANCIAL_KB", "standalone_query": "بودجه بندی",
           "financial_claims": [{"kind": "income", "amount_text": "صد میلیون", "unit_hint": "toman",
                                 "ownership": "self", "period": "monthly"}],
           "conversation_intent": "mixed", "advisory_query": "چطور بودجه‌بندی کنم؟"}
    transport = Mock(side_effect=failure if isinstance(failure, Exception) else None,
                     return_value=failure if isinstance(failure, str) else json.dumps(doc))
    router = Orchestrator(model="fixture", transport=transport, rewrite_follow_up=lambda q, _: q)
    decision = router.route(CASES[3][0])
    transport.assert_called_once()
    assert len(decision.financial_claims) == 1
    assert decision.advisory_query == CASES[3][2]
    assert decision.standalone_query == CASES[3][2]


@pytest.mark.parametrize("mode", ["preview", "signed"])
def test_both_message_routes_preserve_gate(database, monkeypatch, mode):
    from apps.api import product_session_api as api
    monkeypatch.setenv("DEPLOY_MODE", "ip_test")
    monkeypatch.setenv("P4_DB_NAME", "phase4_ephemeral")
    from infra.phase4 import preview

    run_migrations(database)
    owner = "slice-a-" + mode
    database.execute("INSERT INTO auth_l1.owners(owner_id) VALUES (%s)", (owner,))
    with database.transaction():
        database.execute("SET LOCAL ROLE history_app")
        database.execute("SELECT set_config('app.owner_id',%s,true)", (owner,))
        original = database.row_factory
        database.row_factory = dict_row
        try:
            save_snapshot(database, owner, {"monthly_income": "0", "monthly_expenses": "0",
                          "monthly_installments": "0", "emergency_fund": "0", "currency_input_unit": "toman"})
            provider = DeterministicTurnUnderstandingProvider()
            if mode == "preview":
                monkeypatch.setattr(preview, "_transaction", lambda req, raw, path, op: (None, op({"conn": database, "owner": owner})))
                monkeypatch.setattr(preview, "_preview_model", lambda: ("offline", None))
                monkeypatch.setattr(preview, "_REPLIES", preview.OrderedDict())
                client = TestClient(preview.app)
                def send(question, key, prior=None):
                    response = client.post("/v1/messages", json={"client_message_id": key, "idempotency_key": key,
                                           "question": question, "history": [prior] if prior else []})
                    assert response.status_code == 202, response.text
                    response = client.get("/v1/message-requests/live-result", params={
                        "client_message_id": key, "idempotency_key": key})
                    assert response.status_code == 200
                    return response.json().get("financial_gate")
            else:
                proof = SimpleNamespace(owner_id=owner, session_ref="fixture", epoch=1, generation=1)
                monkeypatch.setenv("API_RUNNER_EXECUTION_MODE", "LIVE_DISPATCH")
                monkeypatch.setattr(api, "_PRIVATE_STAGING_PROFILE", None)
                monkeypatch.setattr(api, "_signed_history", lambda req, raw, path, op: (proof, op({
                    "conn": database, "owner": owner, "request_id": "request-123", "trace_id": "trace-123",
                    "account_keys": [],
                })))
                monkeypatch.setattr(api, "_conn", lambda _: nullcontext(database))
                monkeypatch.setattr(api.auth_session, "admit_session_fenced", lambda *args: True)
                monkeypatch.setattr(api.billing_service, "reserve_chat_question", lambda *args: False)
                monkeypatch.setattr(api, "start_t2", lambda *args: {"id": "attempt", "attempt_request_id": "request", "attempt_trace_id": "trace"})
                monkeypatch.setattr(api, "claim_within_signed_t2", lambda *args: object())
                monkeypatch.setattr(api, "_invited_binding_from_status", lambda ctx, status: SimpleNamespace(
                    resolved_conversation_id=status["resolved_conversation_id"], attempt_id="attempt"))
                monkeypatch.setattr(api, "after_definitive_commit", lambda commit, enqueue, q: finish(commit, enqueue, q))
                results = {}
                conversations = {}
                service = SimpleNamespace(quota=None, reserve_slot=lambda *_: True, release_slot=lambda *_: None)
                def enqueue(permit, binding, question, message_id, turns, *, financial_gate, **kwargs):
                    results[message_id] = financial_gate(provider.route(question))
                service.enqueue = enqueue
                monkeypatch.setattr(api, "_arvan_service", lambda: service)
                client = TestClient(api.app)
                def send(question, key, prior=None):
                    response = client.post("/v1/messages", json={"kind": "send_message_request", "contract_version": "product.v1",
                        "requested_conversation_id": conversations.get(prior), "client_message_id": key,
                        "idempotency_key": key, "question": question})
                    assert response.status_code == 202, response.text
                    receipt = response.json()
                    conversations[key] = receipt["resolved_conversation_id"]
                    return results[receipt["message_id"]]

            first = send(CASES[0][0], "slice-a-01")
            assert first["clarification"]["kind"] == "ownership"
            follow = send("ثبت در پرونده من", "slice-a-02", "slice-a-01")
            assert follow["widgets"][0]["new_toman"] == "100000000"
            assert latest_snapshot(database, owner)["monthly_income_toman"] == 100_000_000
            second = send(CASES[3][0], "slice-a-03", "slice-a-02")
            assert second["advisory_query"] == CASES[3][2]
            assert second["clarification"]["kind"] == "conflict"
            assert send(CASES[-1][0], "slice-a-04") is None
            single = send(CASES[1][0], "slice-a-05")
            assert single["clarification"]["kind"] == "conflict"
            assert single["clarification"]["amount"] == 100_000_000
            multi = send(CASES[2][0], "slice-a-06")
            assert multi["clarification"]["kind"] == "debt"
            assert multi["widgets"][0]["new_toman"] == "30000000"
            assert len(multi["clarification"]["remaining"]) == 2
            mixed = send(CASES[4][0], "slice-a-07")
            assert mixed["clarification"]["kind"] == "ownership"
            assert mixed["advisory_query"] == CASES[4][2]
            assert latest_snapshot(database, owner)["monthly_income_toman"] == 100_000_000
        finally:
            database.row_factory = original


def finish(commit, enqueue, question):
    receipt, permit = commit()
    enqueue(permit, question)
    return receipt, True
