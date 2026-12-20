from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import json
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from apps.api import product_session_api as api
from src.phase3.rag_runtime.arvan_live_dispatch import (
    ArvanLiveDispatch, CommittedDispatchPermit, LiveAnswerStore,
)
from src.phase4.domain.validator import load_configuration
from src.phase4.orchestrator.cards import build_presentation, message_finances, project_ui_cards
from src.phase4.orchestrator.schemas import OrchestratorDecision


_, _, QUIZ = load_configuration()
CODE = QUIZ["version_code"]
THREAD = "evaluation-thread"
MESSAGE = "evaluation-message"
SEND = {
    "kind": "send_message_request", "contract_version": "product.v1",
    "client_message_id": "simulation-id", "idempotency_key": "simulation-key",
    "requested_conversation_id": THREAD, "question": "از چه موضوعی برای بهبود وضعیت مالی شروع کنم؟",
}


class FinancialDatabase:
    """In-memory SQL boundary for exercising the real signed HTTP services and dispatcher."""

    isolation_level = None

    def __init__(self):
        self.snapshots = {}
        self.attempts = {}
        self.actions = {}
        self.owners_read = []
        self.version = {"id": 4, "is_active": True, **QUIZ}

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=()):
        query = " ".join(query.split())
        now = datetime.now(timezone.utc)
        record = None
        if query.startswith(("SELECT to_regprocedure(", "SELECT to_regclass(")):
            record = {"ready": False}
        elif query.startswith("SELECT set_config"):
            self.owners_read.append(params[0])
        elif query.startswith("INSERT INTO coach_l1.financial_snapshots"):
            owner, income, expenses, installments, reserve, unit, version, metrics = params
            record = {"id": 98765, "owner_id": owner, "currency_input_unit": unit,
                      "monthly_income_toman": income, "monthly_expenses_toman": expenses,
                      "monthly_installments_toman": installments, "emergency_fund_toman": reserve,
                      "formula_version": version, "computed_metrics": json.loads(metrics),
                      "created_at": now, "updated_at": now}
            self.snapshots[owner] = record
        elif "FROM coach_l1.financial_snapshots" in query:
            record = self.snapshots.get(params[0])
        elif "FROM coach_l1.chat_preferences" in query:
            if params[0] == "private-user-one":
                record = {"answer_style": "standard", "profile_enabled": True, "documents_enabled": False}
        elif "FROM coach_l1.qualitative_profiles" in query:
            record = None
        elif query.startswith("SELECT version_code"):
            owner = params[0]
            attempt = self.attempts.get((owner, self.version["id"]))
            record = {"version_code": CODE, "title": QUIZ["title"],
                      "questions_json": QUIZ["questions_json"], "submitted_result":
                          attempt.get("computed_result_json") if attempt else None}
        elif query.startswith("SELECT id, version_code"):
            assert params == (CODE,)
            record = self.version
        elif query.startswith("INSERT INTO coach_l1.assessment_attempts"):
            answers, owner, ident = params
            record = {"status": "draft", "revision": 1, "answers_json": json.loads(answers),
                      "computed_result_json": None, "updated_at": now, "submitted_at": None}
            self.attempts[owner, ident] = record
        elif query.startswith("UPDATE coach_l1.assessment_attempts"):
            result, owner, ident = params
            record = self.attempts[owner, ident]
            record.update(status="submitted", computed_result_json=json.loads(result), submitted_at=now)
        elif "FROM coach_l1.assessment_attempts" in query:
            record = self.attempts.get((params[0], self.version["id"]))
            if "status = 'submitted'" in query and record and record["status"] != "submitted":
                record = None
        elif query.startswith("INSERT INTO coach_l1.action_tasks"):
            owner, ident, title, category, priority, source, key = params
            assert key
            if (owner, key) not in self.actions:
                record = {"id": ident, "title": title, "category": category, "priority": priority,
                          "source": source, "is_completed": False, "created_at": now}
                self.actions[owner, key] = record
        elif "FROM coach_l1.action_tasks" in query:
            if "suggestion_key = %s" in query:
                record = self.actions.get(params)
            else:
                return Mock(fetchall=lambda: [row for (owner, _), row in self.actions.items() if owner == params[0]])
        else:
            raise AssertionError(query)
        return Mock(fetchone=lambda: record)


@pytest.fixture
def stack(monkeypatch, tmp_path):
    from src.phase4.assessments import context

    db = FinancialDatabase()
    monkeypatch.setattr(context, "_lesson_path", lambda *_: None)
    attempts = {}
    verifier = Mock()
    monkeypatch.setattr(api, "_config", lambda: verifier)
    monkeypatch.setattr(api, "_conn", lambda _: nullcontext(db))
    monkeypatch.setattr(api, "session_ref_digest", lambda _: "digest")
    monkeypatch.setattr(api, "assertion_from_asgi_headers",
                        lambda scope: dict(scope["headers"])[b"x-test-session"].decode())

    @contextmanager
    def admit(conn, compact_assertion, **_):
        assert conn is db
        yield {"session-one": "private-user-one", "session-two": "private-user-two"}[compact_assertion]

    monkeypatch.setattr(api, "protected_transaction", admit)
    monkeypatch.setenv("API_RUNNER_EXECUTION_MODE", "LIVE_DISPATCH")
    orchestrator = Mock()
    orchestrator.route.return_value = OrchestratorDecision("DIRECT_REPLY", "GREETING_SMALLTALK", "از یک اقدام قابل پیگیری شروع کنید.")
    dispatch = ArvanLiveDispatch(Path("unused.sock"), Mock(), LiveAnswerStore(tmp_path),
                                 orchestrator=orchestrator)
    dispatch._exchange = Mock()
    dispatch.cache = Mock(version="test-cache")
    dispatch.cache.lookup.return_value = (None, "cache_miss", "TEST")
    monkeypatch.setattr(api, "_arvan_service", lambda: dispatch)

    def start_t2(conn, owner, *_):
        ident = f"attempt-{len(attempts) + 1}"
        item = {"id": ident, "terminal_code": None, "status": "attempt_pending",
                "attempt_id": ident, "attempt_request_id": ident + "-request",
                "attempt_trace_id": ident + "-trace", "owner_user_id": owner, "message_id": MESSAGE}
        attempts[owner] = item
        return item

    def make_binding(ctx, item):
        return SimpleNamespace(
            attempt_id=item["attempt_id"], attempt_request_id=item["attempt_request_id"],
            attempt_trace_id=item["attempt_trace_id"], owner_user_id=ctx["owner"],
            resolved_conversation_id=THREAD, digest=lambda: item["attempt_id"],
        )

    def claim(conn, owner, item):
        permit = Mock(spec=CommittedDispatchPermit)
        permit.binding = SimpleNamespace(engine_request_id=item["attempt_id"],
                                         product_request_id=item["attempt_request_id"],
                                         trace_id=item["attempt_trace_id"])
        permit.owner_id = owner
        return permit

    def read_status(conn, owner, *_args, **_kwargs):
        if owner not in attempts:
            raise api.history.NotFound()
        return attempts[owner]

    def after_commit(commit, enqueue, question):
        receipt, permit = commit()
        enqueue(permit, question)
        return receipt, True

    monkeypatch.setattr(api, "start_t2", start_t2)
    monkeypatch.setattr(api, "_invited_binding_from_status", make_binding)
    monkeypatch.setattr(api, "claim_within_signed_t2", claim)
    monkeypatch.setattr(api, "after_definitive_commit", after_commit)
    monkeypatch.setattr(api.history, "send_t1", lambda *_args, **_kwargs: {
        "disposition": "created", "message_id": MESSAGE,
    })
    monkeypatch.setattr(api.history, "_send_success", lambda receipt, code: JSONResponse(receipt, code))
    monkeypatch.setattr(api.history, "read_status", read_status)
    monkeypatch.setattr(api.history, "messages", lambda conversation, request, ctx:
                        JSONResponse({"items": [{"role": "user", "message_id": MESSAGE}]}))
    monkeypatch.setattr(api, "latest_attempts_by_message",
                        lambda conn, owner, *_: {MESSAGE: {"id": attempts[owner]["id"], "state": "running"}}
                        if owner in attempts else {})
    try:
        yield db, dispatch
    finally:
        dispatch.close()


def _poll(client):
    deadline = monotonic() + 3
    path = ("/v1/message-requests/live-result?requested_conversation_id=" + THREAD +
            "&client_message_id=simulation-id&idempotency_key=simulation-key")
    while monotonic() < deadline:
        response = client.get(path)
        assert response.status_code == 200, response.text
        wire = response.json()
        if wire["state"] != "PENDING":
            return wire
        sleep(.01)
    pytest.fail("live result did not complete")


@pytest.mark.parametrize("fundamentals,choice,stage,next_stage", [
    ((0, 9000000, 4000000, 0), "low", "ناتوانی مالی", "تقلّای مالی"),
    ((20000000, 10000000, 0, 0), "high", "تعادل مالی", "تاب‌آوری مالی"),
    ((20000000, 13000000, 7000000, 10000000), "high", "تعادل مالی", "تاب‌آوری مالی"),
    ((40000000, 16000000, 4000000, 90000000), "high", "رفاه مالی", None),
])
def test_signed_profile_assessment_actions_send_poll_and_history(stack, fundamentals, choice, stage, next_stage):
    db, dispatch = stack
    income, expenses, installments, fund = fundamentals
    with TestClient(api.app, headers={"x-test-session": "session-one"}) as client:
        response = client.post("/v1/profile", json={
            "monthly_income": income, "monthly_expenses": expenses,
            "monthly_installments": installments, "emergency_fund": fund, "currency_input_unit": "toman",
        })
        assert response.status_code == 201
        metrics = response.json()["snapshot"]["computed_metrics"]
        assert metrics["dti"] == (round(installments / income, 6) if income else None)
        assert len(client.get("/v1/assessments/active").json()["assessment"]["questions_json"]) == 15
        pick = max if choice == "high" else min
        answers = {ident: pick(points, key=points.get) for ident, points in
                   QUIZ["scoring_rules_json"]["choice_points"].items()}
        draft = client.put("/v1/assessments/draft", json={"version_code": CODE, "revision": 0, "answers": answers})
        assert draft.status_code == 200
        assert client.get("/v1/assessments/draft").json()["draft"]["answers_json"] == answers
        submit = client.post("/v1/assessments/submit", json={"version_code": CODE, "revision": 1})
        assert submit.status_code == 200
        assert len(submit.json()["attempt"]["computed_result_json"]["dimension_scores"]) == 5
        plan = client.post("/v1/actions", json={"generate": True})
        assert 3 <= len(plan.json()["items"]) <= 5
        sent = client.post("/v1/messages", json=SEND)
        assert sent.status_code == 202, sent.text
        wire = _poll(client)
        assert wire["reply"] and wire["outcome"] == "CONVERSATIONAL"
        cards = {card["kind"]: card for card in wire["ui_cards"]}
        assert cards["financial_health"]["score"] == metrics["score"]
        assert (cards["capability_ladder"]["current"], cards["capability_ladder"]["next"]) == (stage, next_stage)
        task = cards["action_30d"]
        assert task["title"] in {item["title"] for item in plan.json()["items"]}
        payload = {"title": task["title"], "category": task["category"], "priority": "medium", "source": "chat"}
        first = client.post("/v1/actions", json=payload).json()["items"][0]
        second = client.post("/v1/actions", json=payload).json()["items"][0]
        assert first["id"] == second["id"]
        history = client.get(f"/v1/conversations/{THREAD}/messages")
        assert history.json()["staging_live_answers"][MESSAGE]["ui_cards"] == wire["ui_cards"]
        assert "private-user" not in json.dumps(wire["ui_cards"]) and "98765" not in json.dumps(wire["ui_cards"])

    with TestClient(api.app, headers={"x-test-session": "session-two"}) as other:
        assert other.get("/v1/profile").json()["snapshot"] is None
        assert other.get(f"/v1/conversations/{THREAD}/messages").json()["staging_live_answers"] == {}
        assert other.post("/v1/messages", json=SEND).status_code == 202
        assert "ui_cards" not in _poll(other)

    assert db.owners_read == ["private-user-one", "private-user-two"]
    dispatch._exchange.assert_not_called()
    dispatch.cache.save.assert_not_called()


def test_explicit_message_amounts_compute_locally_with_no_worker_router_or_public_cache(stack):
    _, dispatch = stack
    with TestClient(api.app, headers={"x-test-session": "session-one"}) as client:
        question = "درآمدم ۲۰ میلیون تومان و ۹ میلیون تومان قسط میدم"
        assert client.post("/v1/messages", json={**SEND, "question": question}).status_code == 202
        wire = _poll(client)
        assert wire["ui_cards"] == [{"kind": "financial_health", "origin": "message", "dti": .45}]
        assert "همین پیام" in wire["reply"]
        dispatch.orchestrator.route.assert_not_called()
        dispatch._exchange.assert_not_called()
        dispatch.cache.lookup.assert_not_called()
        dispatch.cache.save.assert_not_called()


def test_message_zero_division_ambiguous_values_and_private_wire_fallback():
    figures = message_finances("درآمد ۰ ریال، قسط ۴۰۰٬۰۰۰ ریال")
    assert figures == {"income": 0, "installments": 40000}
    presentation = build_presentation(figures=figures)
    assert "قابل محاسبه نیستند" in presentation.local_reply
    assert not presentation.ui_cards
    ambiguous = build_presentation(figures=message_finances("درآمد ۱۰ میلیون، درآمد ۲۰ میلیون، قسط ۱ میلیون"))
    assert ambiguous.local_reply and not ambiguous.ui_cards
    good = {"kind": "financial_health", "origin": "message", "dti": .45}
    bad = {**good, "owner_id": "private-user"}
    assert project_ui_cards([bad, good, {"kind": ["action_30d"]}]) == [good]
    ready = {"state": "READY", "outcome": "CONVERSATIONAL", "claims": [], "reply": "متن جواب"}
    assert api._live_result_wire({**ready, "ui_cards": [bad]}) == ready
    assert "ui_cards" not in api._live_result_wire({
        "state": "UNKNOWN", "outcome": None, "claims": [], "failure": "TIMEOUT", "ui_cards": [good],
    })


def test_retrieval_receives_only_question_and_cards_remain_in_private_result(stack):
    _, dispatch = stack
    dispatch.orchestrator.route.return_value = OrchestratorDecision(
        "CALL_RAG", "FINANCIAL_KB", standalone_query="صندوق اضطراری چه کاربردی دارد؟",
    )
    dispatch._exchange.side_effect = lambda payload, timeout: {
        "attempt_id": payload["attempt_id"], "source": {"question": payload["question"]},
    }
    dispatch.generate.return_value = {"outcome": "NO_ANSWER", "claims": [], "issues": []}
    with TestClient(api.app, headers={"x-test-session": "session-one"}) as client:
        assert client.post("/v1/profile", json={
            "monthly_income": 12345678, "monthly_expenses": 4500000,
            "monthly_installments": 2500000, "emergency_fund": 84000000, "currency_input_unit": "toman",
        }).status_code == 201
        assert client.post("/v1/messages", json=SEND).status_code == 202
        wire = _poll(client)
        assert wire["outcome"] == "NO_ANSWER" and wire["ui_cards"]
        assert dispatch._exchange.call_args.args[0] == {
            "attempt_id": "attempt-1", "question": "صندوق اضطراری چه کاربردی دارد؟",
        }
        turns = dispatch.generate.call_args.args[2]
        assert "توانمندی مالی" in turns[-1]["answer"] and "12345678" not in repr(turns)
        dispatch.cache.lookup.assert_not_called()
        dispatch.cache.save.assert_not_called()
