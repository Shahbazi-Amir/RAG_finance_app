"""Structured chat, deterministic parsing, and real PostgreSQL ledger contracts."""

import pytest
from psycopg.rows import dict_row

from src.phase4.calculators.ledger_parser import LedgerEvent, parse_ledger_event
from src.phase4.orchestrator.cleo import EventConflict, coach_turn, ingest_event
from src.phase4.profile.service import latest_snapshot
from src.phase4.release.migrations import run_migrations
from test_slice10_assessment_packs import database


@pytest.mark.parametrize(("text", "source", "expected"), [
    ("امروز ۳ میلیون برای صندوق اضطراری کنار گذاشتم", "chat", LedgerEvent("reserve_deposit", 3_000_000)),
    ("درآمدم شد ۴۰ میلیون", "chat", LedgerEvent("monthly_income", 40_000_000)),
    ("هزینه ماهانه‌ام ۲۵ میلیونه", "chat", LedgerEvent("monthly_expenses", 25_000_000)),
    ("قسطم ٨ میلیونه", "chat", LedgerEvent("monthly_installments", 8_000_000)),
    ("اگر درآمدم شد ۴۰ میلیون چطور بودجه ببندم؟", "chat", None),
    ("درآمد دوستم شد ۴۰ میلیون", "chat", None),
    ("درآمدم شد ۴۰ میلیون، این اعداد مثالی‌اند", "chat", None),
    ("درآمدم شد ۴۰ میلیون، ثبتش کن", "chat", None),
    ("۵ میلیون به صندوق اضطراری اضافه کن", "chat", None),
    ("درآمد ماهانهٔ من ۴۵ میلیون تومان شد", "chat", None),
    ("بانک ملت\nواریز: ۱۲٬۰۰۰ ریال\nمانده: ۳۰٬۰۰۰ ریال", "sms", LedgerEvent("credit", 1200)),
    ("برداشت: 4,500 IRR\nحساب: 1234", "sms", LedgerEvent("debit", 450)),
    ("مانده: ۳۰٬۰۰۰ ریال", "sms", None),
    ("برداشت: 4,500 IRR\nواریز: 1,000 IRR", "sms", None),
    ("برداشت: ۴۵۰۰ تومان", "sms", None),
])
def test_ledger_parses_only_unambiguous_amounts(text, source, expected):
    assert parse_ledger_event(text, source) == expected


def test_onboarding_widgets_owner_scope_and_idempotent_ingestion(database):
    run_migrations(database)
    database.execute("INSERT INTO auth_l1.owners(owner_id) VALUES ('cleo-test'), ('cleo-other')")
    with database.transaction():
        database.execute("SET LOCAL ROLE history_app")
        database.execute("SELECT set_config('app.owner_id','cleo-test',true)")
        original = database.row_factory
        database.row_factory = dict_row
        try:
            profile = {"monthly_income": "30000000", "monthly_expenses": "22000000",
                       "monthly_installments": "5000000", "emergency_fund": "1000000", "currency_input_unit": "toman"}
            onboarding = {"question": "سنجش سریع", "idempotency_key": "start-1",
                          "tool": "onboarding", "profile": profile, "concern": "reserve"}
            welcome = coach_turn(database, "cleo-test", onboarding)
            first = latest_snapshot(database, "cleo-test")
            assert coach_turn(database, "cleo-test", onboarding) == welcome
            assert latest_snapshot(database, "cleo-test")["id"] == first["id"]
            assert [widget["kind"] for widget in welcome["widgets"]] == ["financial_health", "action_checklist"]
            assert welcome["widgets"][0]["monthly_surplus_toman"] == "3000000"
            assert welcome["widgets"][1]["tasks"]
            assert coach_turn(database, "cleo-test", {"question": "یک درس", "idempotency_key": "quiz-1",
                                                       "tool": "lesson"})["widgets"][0]["source"]["direct_author"] == "کمیل رودی"
            command = {"source": "chat", "text": "امروز ۳ میلیون برای صندوق اضطراری کنار گذاشتم",
                       "idempotency_key": "deposit-1"}
            applied = ingest_event(database, "cleo-test", command)
            delta = applied["widgets"][0]
            assert delta["previous_toman"] == "1000000" and delta["new_toman"] == "4000000"
            assert delta["score_change"] > 0
            latest = latest_snapshot(database, "cleo-test")
            assert ingest_event(database, "cleo-test", command) == applied
            assert latest_snapshot(database, "cleo-test")["id"] == latest["id"]
            with pytest.raises(EventConflict):
                ingest_event(database, "cleo-test", {**command, "text": "درآمدم شد ۴۰ میلیون"})
            sms = {"source": "sms", "text": "بانک ملت\nبرداشت: ۵٬۰۰۰ ریال\nمانده: ۳۰٬۰۰۰ ریال",
                   "idempotency_key": "bank-1"}
            banking = ingest_event(database, "cleo-test", sms)
            assert banking["widgets"][0]["new_toman"] == "-500"
            assert banking["widgets"][0]["score_change"] == 0
            assert ingest_event(database, "cleo-test", sms) == banking
            assert latest_snapshot(database, "cleo-test")["monthly_income_toman"] == 30_000_000
            database.execute("SELECT set_config('app.owner_id','cleo-other',true)")
            assert database.execute("SELECT COUNT(*) AS total FROM coach_l1.financial_events").fetchone()["total"] == 0
            assert latest_snapshot(database, "cleo-other") is None
        finally:
            database.row_factory = original


@pytest.mark.parametrize(("failure", "status", "code"), [
    (TimeoutError("private deadline"), 504, "TIMEOUT"),
    (OSError("private provider error"), 503, "TEMPORARY_UNAVAILABLE"),
    ("session", 401, "QUOTA_OR_SESSION_EXPIRED"),
])
def test_coach_http_errors_preserve_public_chat_codes(failure, status, code):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from apps.api.product_session_api import _HISTORY_ERRORS, _history_error
    from apps.api.routers.cleo import build_cleo_router
    from src.phase3.auth.transactional_admission import DeviceSessionRejected

    def signed(*args):
        if failure == "session":
            raise DeviceSessionRejected()
        raise failure

    app = FastAPI()
    app.include_router(build_cleo_router(signed, _HISTORY_ERRORS, _history_error))
    with TestClient(app) as client:
        response = client.post("/v1/coach/turns", json={"question": "بودجه"})
    assert response.status_code == status
    assert response.headers["X-Chat-Error-Code"] == code
    assert "private" not in response.text
    if status == 401:
        assert response.headers["X-Product-Session-Invalid"] == "1"


@pytest.mark.parametrize(("result", "code"), [
    ({"state": "READY", "outcome": "NO_ANSWER", "claims": []}, "NOT_IN_SOURCES"),
    ({"state": "REVIEW_REQUIRED", "outcome": None, "claims": [],
      "failure": "NO_USABLE_RESPONSE"}, "UNUSABLE_RESPONSE"),
    ({"state": "UNKNOWN", "outcome": None, "claims": [], "failure": "TIMEOUT"}, "TIMEOUT"),
    ({"state": "UNKNOWN", "outcome": None, "claims": [],
      "failure": "PROVIDER_UNAVAILABLE"}, "TEMPORARY_UNAVAILABLE"),
])
def test_existing_history_wire_keeps_terminal_outcomes_distinct(result, code):
    from apps.api.product_session_api import _live_result_wire

    response = _live_result_wire(result)
    assert response["error_code"] == code
    assert response["state"] == result["state"]
    assert response["outcome"] == result["outcome"]


def test_coach_receipt_replays_exact_reply_and_is_owner_scoped(database):
    from src.phase4.orchestrator.cleo import coach_turn_with_receipt, coach_turn_receipt

    run_migrations(database)
    database.execute("INSERT INTO auth_l1.owners(owner_id) VALUES ('receipt-a'), ('receipt-b')")
    with database.transaction():
        database.execute("SET LOCAL ROLE history_app")
        database.execute("SELECT set_config('app.owner_id','receipt-a',true)")
        original = database.row_factory
        database.row_factory = dict_row
        try:
            command = {"question": "درس کوتاه", "tool": "lesson", "idempotency_key": "receipt-1"}
            assert coach_turn_receipt(database, "receipt-a", "receipt-1") == {"state": "UNKNOWN"}
            reply = coach_turn_with_receipt(database, "receipt-a", command)
            assert coach_turn_with_receipt(database, "receipt-a", command) == reply
            assert coach_turn_receipt(database, "receipt-a", "receipt-1") == {
                "state": "READY", "question": command["question"], "result": reply,
            }
            with pytest.raises(EventConflict):
                coach_turn_with_receipt(database, "receipt-a", {**command, "question": "پرسش دیگر"})
            generic = {"question": "بودجه چیست؟", "idempotency_key": "receipt-2"}
            assert coach_turn_with_receipt(database, "receipt-a", generic) is None
            assert coach_turn_receipt(database, "receipt-a", "receipt-2") == {
                "state": "READY", "question": generic["question"], "result": None,
            }
            profile = {"monthly_income": "30000000", "monthly_expenses": "22000000",
                       "monthly_installments": "5000000", "emergency_fund": "1000000",
                       "currency_input_unit": "toman"}
            coach_turn_with_receipt(database, "receipt-a", {
                "question": "سنجش سریع", "idempotency_key": "receipt-onboard", "tool": "onboarding",
                "profile": profile, "concern": "reserve",
            })
            event = {"question": "امروز ۳ میلیون برای صندوق اضطراری کنار گذاشتم", "idempotency_key": "receipt-event"}
            applied = coach_turn_with_receipt(database, "receipt-a", event)
            assert coach_turn_receipt(database, "receipt-a", "receipt-event")["result"] == applied
            assert coach_turn_with_receipt(database, "receipt-a", event) == applied
            assert latest_snapshot(database, "receipt-a")["emergency_fund_toman"] == 4_000_000
            database.execute("SELECT set_config('app.owner_id','receipt-b',true)")
            assert coach_turn_receipt(database, "receipt-a", "receipt-1") == {"state": "UNKNOWN"}
            assert coach_turn_receipt(database, "receipt-b", "receipt-1") == {"state": "UNKNOWN"}
        finally:
            database.row_factory = original


def test_coach_status_is_signed_read_only_and_rejects_ambiguous_keys(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from apps.api import product_session_api
    from apps.api.routers import cleo

    calls = []

    def receipt(conn, owner, key):
        calls.append((owner, key))
        return {"state": "UNKNOWN"}

    def signed(request, raw, path, action):
        assert request.method == "GET"
        assert raw == b"" and path == b"/v1/coach/turns/status"
        return None, action({"conn": None, "owner": "signed-owner"})

    monkeypatch.setattr(cleo, "coach_turn_receipt", receipt)
    app = FastAPI()
    app.include_router(cleo.build_cleo_router(
        signed, product_session_api._HISTORY_ERRORS, product_session_api._history_error))
    with TestClient(app) as client:
        response = client.get("/v1/coach/turns/status?idempotency_key=receipt-1")
        assert response.status_code == 200 and response.json() == {"state": "UNKNOWN"}
        assert response.headers["Cache-Control"] == "no-store"
        assert client.get("/v1/coach/turns/status?idempotency_key=a&idempotency_key=b").status_code == 422
        assert client.get("/v1/coach/turns/status?idempotency_key=a&owner=b").status_code == 422
    assert calls == [("signed-owner", "receipt-1")]
