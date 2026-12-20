from contextlib import contextmanager, nullcontext
import json
from pathlib import Path
import re
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from apps.api import product_session_api
from src.phase3.rag_runtime.arvan_live_dispatch import ArvanLiveDispatch, CommittedDispatchPermit
from src.phase4.assessments.context import load_chat_context
from src.phase4.calculators.assessment import score_assessment
from src.phase4.orchestrator.schemas import OrchestratorDecision


_ROOT = Path(__file__).resolve().parents[2]
_SAMPLE = json.loads((_ROOT / "src/phase4/assessments/sample.json").read_text())
_CODE = _SAMPLE["version_code"]
_ROUTES = "/v1/assessments"


def test_019_constraints_rls_and_immutable_seed():
    up = (_ROOT / "infra/postgres/migrations/019_assessments.up.sql").read_text()
    down = (_ROOT / "infra/postgres/migrations/019_assessments.down.sql").read_text()
    for table in ("assessment_versions", "assessment_attempts"):
        for clause in ("ENABLE", "FORCE"):
            assert f"ALTER TABLE coach_l1.{table} {clause} ROW LEVEL SECURITY;" in up
        assert f"DROP TABLE IF EXISTS coach_l1.{table};" in down
    assert up.count("REFERENCES auth_l1.owners(owner_id)") == 2
    assert "PRIMARY KEY (user_id, version_id)" in up
    assert "REFERENCES coach_l1.assessment_versions(id)" in up
    assert "CHECK (status IN ('draft', 'submitted'))" in up
    owner = "(user_id = NULLIF(current_setting('app.owner_id',true),'')"
    assert f"USING {owner})" in up
    assert f"WITH CHECK {owner}" in up
    assert "owner_id IS NULL OR owner_id = NULLIF(current_setting('app.owner_id',true),'')" in up
    assert "BEFORE UPDATE OR DELETE" in up
    assert "(to_jsonb(OLD) - 'is_active') = (to_jsonb(NEW) - 'is_active')" in up
    assert "IF OLD.status = 'submitted' THEN" in up
    code, title, questions, rules = re.findall(r"\$sample\$(.*?)\$sample\$", up, re.S)
    assert (code, title) == (_CODE, _SAMPLE["title"])
    assert json.loads(questions) == _SAMPLE["questions_json"]
    assert json.loads(rules) == _SAMPLE["scoring_rules_json"]
    assert len(_SAMPLE["questions_json"]) == 5


@pytest.mark.parametrize(("choice", "score", "status"), [
    ("low", 0, "قرمز"), ("mid", 50, "زرد"), ("high", 100, "سبز"),
])
def test_assessment_scoring_is_deterministic(choice, score, status):
    rules = _SAMPLE["scoring_rules_json"]
    answers = dict.fromkeys(rules["weights"], choice)
    assert score_assessment(answers, rules) == {"score": score, "status": status}
    answers.pop("debt")
    with pytest.raises(ValueError):
        score_assessment(answers, rules)


@pytest.fixture
def signed_app(monkeypatch):
    conn = Mock()
    verifier = Mock()
    monkeypatch.setattr(product_session_api, "_config", lambda: verifier)
    monkeypatch.setattr(product_session_api, "_conn", lambda _: nullcontext(conn))
    monkeypatch.setattr(product_session_api, "session_ref_digest", lambda _: "digest")
    monkeypatch.setattr(product_session_api, "assertion_from_asgi_headers", lambda _: "test-assertion")

    @contextmanager
    def admit(connection, **request):
        assert connection is conn
        assert request["raw_path"].startswith(b"/v1/assessments/")
        assert request["raw_query"] == b""
        yield "owner-a"

    monkeypatch.setattr(product_session_api, "protected_transaction", admit)
    return product_session_api.app, conn


def test_assessment_routes_require_authentication():
    with TestClient(product_session_api.app) as client:
        for response in (client.get(f"{_ROUTES}/active"), client.get(f"{_ROUTES}/draft"),
                         client.put(f"{_ROUTES}/draft", json={}), client.post(f"{_ROUTES}/submit", json={})):
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"


def test_draft_recovery_stale_autosave_and_idempotent_submit(signed_app):
    app, conn = signed_app
    attempts = {}
    version = {"id": 9, **_SAMPLE, "is_active": True}

    def execute(query, params=()):
        query = " ".join(query.split())
        row = None
        if query.startswith("SELECT version_code"):
            row = {key: version[key] for key in ("version_code", "title", "questions_json")}
        elif query.startswith("SELECT id"):
            assert params == (_CODE,)
            row = version
        elif query.startswith("INSERT"):
            answers, owner, ident = params
            assert "ON CONFLICT (user_id, version_id) DO NOTHING" in query
            if (owner, ident) not in attempts:
                row = {"status": "draft", "revision": 1, "answers_json": json.loads(answers)}
                attempts[owner, ident] = row
        elif query.startswith("SELECT v.version_code"):
            assert "a.user_id = %s AND a.status = 'draft'" in query
            attempt = attempts.get((params[0], version["id"]))
            if attempt and attempt["status"] == "draft":
                row = {"version_code": _CODE, **attempt}
        elif query.startswith("SELECT status"):
            assert query.endswith("FOR UPDATE")
            row = attempts.get(params)
        elif "SET answers_json" in query:
            answers, owner, ident, revision = params
            assert "status = 'draft' AND revision = %s" in query
            attempt = attempts[owner, ident]
            if attempt["status"] == "draft" and attempt["revision"] == revision:
                attempt.update(answers_json=json.loads(answers), revision=revision + 1)
                row = attempt
        else:
            assert "SET status = 'submitted'" in query
            result, owner, ident = params
            row = attempts[owner, ident]
            row.update(status="submitted", computed_result_json=json.loads(result))
        return Mock(fetchone=lambda: row)

    conn.execute.side_effect = execute
    answers = dict.fromkeys(_SAMPLE["scoring_rules_json"]["weights"], "high")
    with TestClient(app) as client:
        assert client.get(f"{_ROUTES}/active").json()["assessment"]["version_code"] == _CODE
        first = client.put(f"{_ROUTES}/draft", json={
            "version_code": _CODE, "revision": 0, "answers": {"budget": "low"},
        })
        assert first.status_code == 200
        assert first.json()["draft"]["revision"] == 1
        assert client.post(f"{_ROUTES}/submit", json={"version_code": _CODE, "revision": 1}).status_code == 422

    with TestClient(app) as refreshed:
        draft = f"{_ROUTES}/draft"
        submit = f"{_ROUTES}/submit"
        assert refreshed.get(draft).json()["draft"]["answers_json"] == {"budget": "low"}
        assert refreshed.put(draft, json={
            "version_code": _CODE, "revision": 1, "answers": answers,
        }).json()["draft"]["revision"] == 2
        assert refreshed.put(draft, json={
            "version_code": _CODE, "revision": 1, "answers": {},
        }).status_code == 409
        submission = {"version_code": _CODE, "revision": 2}
        result = refreshed.post(submit, json=submission)
        assert result.status_code == 200
        assert result.json()["attempt"]["computed_result_json"] == {"score": 100, "status": "سبز"}
        assert refreshed.post(submit, json=submission).json() == result.json()
        assert refreshed.get(draft).json() == {"draft": None}
        assert refreshed.put(draft, json={**submission, "answers": {}}).status_code == 409


@pytest.mark.parametrize(("snapshot", "attempt", "expected"), [
    (None, None, ""),
    ({"computed_metrics": {"status": "سبز"}, "monthly_income_toman": 123456}, None,
     "وضعیت کلی پروفایل مالی: سبز"),
    (None, {"computed_result_json": {"status": "زرد", "score": 76}}, "سطح آخرین آزمون سلامت مالی: زرد"),
    ({"computed_metrics": {"status": "قرمز"}}, {"computed_result_json": {"status": "سبز"}},
     "وضعیت کلی پروفایل مالی: قرمز؛ سطح آخرین آزمون سلامت مالی: سبز"),
])
def test_chat_summary_is_coarse_owner_scoped_and_reads_latest(snapshot, attempt, expected):
    conn = Mock()
    conn.execute.side_effect = [Mock(fetchone=lambda: snapshot), Mock(fetchone=lambda: attempt), Mock(fetchone=lambda: None)]
    assert load_chat_context(conn, "owner-a") == expected
    for call in conn.execute.call_args_list:
        assert call.args[1] == ("owner-a",)
    assert "ORDER BY id DESC" in conn.execute.call_args_list[0].args[0]
    assert "status = 'submitted'" in conn.execute.call_args_list[1].args[0]


def test_chat_context_opens_owner_scoped_transaction(monkeypatch):
    conn = Mock()
    conn.transaction.return_value = nullcontext()
    conn.execute.side_effect = [None, *[Mock(fetchone=lambda: None) for _ in range(4)]]
    connect = Mock(return_value=nullcontext(conn))
    monkeypatch.setattr(product_session_api, "_conn", connect)
    assert product_session_api._assessment_chat_context("owner-a") == ""
    connect.assert_called_once_with("history")
    conn.transaction.assert_called_once_with()
    assert conn.execute.call_args_list[0].args == (
        "SELECT set_config('app.owner_id', %s, true)", ("owner-a",))


def test_dispatch_loads_context_for_each_message_and_keeps_it_private():
    orchestrator = Mock()
    question = "سواد مالی چیست؟"
    orchestrator.route.return_value = OrchestratorDecision(
        "CALL_RAG", "FINANCIAL_KB", standalone_query=question)
    generate = Mock(return_value={"outcome": "NO_ANSWER", "claims": [], "issues": []})
    dispatch = ArvanLiveDispatch(Path("unused.sock"), generate, orchestrator=orchestrator)
    dispatch.cache = Mock(version="test-cache")
    dispatch.cache.lookup.return_value = (None, "cache_miss", "TEST")
    dispatch._exchange = Mock(side_effect=lambda payload, _timeout: {
        "attempt_id": payload["attempt_id"], "source": {"question": payload["question"]},
    })
    summary = "وضعیت کلی پروفایل مالی: سبز؛ حافظهٔ کیفی خصوصی: شغل برنامه نویس"
    load_context = Mock(side_effect=["", summary])
    try:
        for number in (1, 2):
            attempt_id = f"attempt-{number}"
            permit = Mock(spec=CommittedDispatchPermit)
            permit.binding = SimpleNamespace(engine_request_id=attempt_id, product_request_id="request",
                                             trace_id="trace")
            permit.owner_id = "owner-a"
            conversation = f"conversation-{number}"
            binding = SimpleNamespace(
                attempt_id=attempt_id, attempt_request_id="request", attempt_trace_id="trace",
                owner_user_id="owner-a", resolved_conversation_id=conversation,
                digest=lambda: attempt_id,
            )
            completed = Event()
            slot = ("owner-a", conversation)
            assert dispatch.reserve_slot(slot)
            dispatch.enqueue(permit, binding, question, f"message-{number}", slot=slot,
                             on_complete=lambda *_: completed.set(), context_loader=load_context)
            assert completed.wait(2)
        assert [call.args for call in load_context.call_args_list] == [("owner-a",), ("owner-a",)]
        assert [call.args for call in orchestrator.route.call_args_list] == [(question, ()), (question, ())]
        assert [call.args[0]["question"] for call in dispatch._exchange.call_args_list] == [question, question]
        assert generate.call_args_list[0].args == ({"question": question}, "attempt-1")
        assert generate.call_args_list[1].args[2] == (
            {"question": "خلاصهٔ زندهٔ سلامت مالی کاربر", "answer": summary},
        )
        dispatch.cache.lookup.assert_called_once()
        dispatch.cache.save.assert_not_called()
    finally:
        dispatch.close()
