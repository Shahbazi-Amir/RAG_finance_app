"""Financial declarations and conversation-scoped clarification."""
import pytest
from psycopg.rows import dict_row

from src.phase4.calculators.ledger_parser import (
    LedgerEvent, parse_financial_declaration, parse_ledger_event,
)
from src.phase4.orchestrator.cleo import coach_turn_with_receipt
from src.phase4.profile.service import latest_snapshot, memar_summary, save_snapshot
from src.phase4.release.migrations import run_migrations
from test_slice10_assessment_packs import database


@pytest.mark.parametrize(("question", "kind", "amount"), [
    ("بدهی من صد میلیونه", "debt", 100_000_000),
    ("قرض دارم ۲۰ میلیون", "debt", 20_000_000),
    ("۵۰ میلیون لازم دارم", "need", 50_000_000),
    ("قسط ماهانه‌ام ۸ میلیونه", "monthly_installments", 8_000_000),
    ("درآمدم ۳۵ میلیونه", "monthly_income", 35_000_000),
    ("دریافتی‌ام 50 م", "monthly_income", 50_000_000),
    ("خرجم بیست و پنج میلیون", "monthly_expenses", 25_000_000),
    ("پس‌اندازم ۲۰ تومن", "savings_balance", 20),
    ("مقروضم صد و بیست میلیون", "debt", 120_000_000),
    ("وام دارم ۲۰ میلیون", "debt", 20_000_000),
])
def test_declaration(question, kind, amount):
    assert parse_financial_declaration(question) == LedgerEvent(kind, amount)
    if kind in {"debt", "need"}:
        assert parse_ledger_event(question, "chat") is None


@pytest.mark.parametrize("question", ["اگر ۵۰ میلیون لازم دارم چه کنم؟", "درآمد دوستم ۳۵ میلیون", "قرض دارم ۲۰ میلیون، این یک مثال است"])
def test_does_not_infer_from_questions(question):
    assert parse_financial_declaration(question) is None


def test_clarification_history_and_exact_categories(database):
    run_migrations(database)
    database.execute("INSERT INTO auth_l1.owners(owner_id) VALUES ('clarification-owner'),('clarification-other')")
    with database.transaction():
        database.execute("SET LOCAL ROLE history_app")
        database.execute("SELECT set_config('app.owner_id','clarification-owner',true)")
        original = database.row_factory
        database.row_factory = dict_row
        try:
            owner = "clarification-owner"
            before = save_snapshot(database, owner, {
                "monthly_income": "35000000", "monthly_expenses": "15000000",
                "monthly_installments": "0", "emergency_fund": "1000000", "currency_input_unit": "toman",
            })
            def turn(question, key, cid=None):
                return coach_turn_with_receipt(database, owner, {
                    "question": question, "idempotency_key": "slice22-" + key, "conversation_id": cid,
                })

            direct = turn("قسط ماهانه‌ام ۸ میلیونه", "direct-1")
            assert direct["widgets"][0]["new_toman"] == "8000000"
            direct = turn("درآمدم ۳۵ میلیونه", "direct-2")
            assert direct["widgets"][0]["new_toman"] == "35000000"
            ambiguity = turn("قرض دارم ۲۰ میلیون", "loan-1")
            loan_cid = ambiguity["history"]["conversation_id"]
            chosen = turn("قسط ماهانه", "loan-2", loan_cid)
            assert chosen["widgets"][0]["new_toman"] == "20000000"
            before = latest_snapshot(database, owner)

            first = turn("بدهی من صد میلیونه", "debt-1")
            cid = first["history"]["conversation_id"]
            assert first["widgets"][0]["options"] == ["کل بدهی", "قسط ماهانه"]
            assert latest_snapshot(database, owner)["id"] == before["id"]
            assert turn("کل بدهی", "unrelated") is None
            follow = turn("کل بدهی", "debt-2", cid)
            assert follow["clarification"]["kind"] == "installment"
            assert latest_snapshot(database, owner)["id"] == before["id"]
            result = turn("قسط ماهانه‌اش ۸ میلیون", "debt-3", cid)
            assert result["widgets"][0]["new_toman"] == "100000000"
            assert turn("قسط ماهانه‌اش ۸ میلیون", "debt-3", cid) == result
            profile = memar_summary(database, owner)["profile"]
            assert profile["debts_json"][0]["balance"] == "100000000"
            assert profile["monthly_installments"] == "8000000"
            need = turn("۵۰ میلیون لازم دارم", "need-1", cid)
            assert need["clarification"]["kind"] == "need"
            goal = turn("هدف پس‌انداز و خرید آینده", "need-2", cid)
            assert goal["widgets"][0]["new_toman"] == "50000000"
            profile = memar_summary(database, owner)["profile"]
            assert "50000000 تومان" in profile["funds_meta_json"]["savings"]["goals"][0]
            assert profile["savings_fund_balance"] == "0"
            assert turn("هدف پس‌انداز و خرید آینده", "need-3", cid) is None
            expense = turn("۵۰ میلیون لازم دارم", "expense-1", cid)
            assert expense["clarification"]["kind"] == "need"
            assert turn("هزینه ضروری ماهانه", "expense-2", cid)["widgets"][0]["new_toman"] == "50000000"
            assert latest_snapshot(database, owner)["monthly_expenses_toman"] == 50_000_000
            assert memar_summary(database, owner)["profile"]["monthly_needs_amount"] == "50000000"
            database.execute("SELECT set_config('app.owner_id','clarification-other',true)")
            assert latest_snapshot(database, "clarification-other") is None
        finally:
            database.row_factory = original


def test_clarification_http_router(database):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from apps.api.routers.cleo import build_cleo_router

    database.execute("INSERT INTO auth_l1.owners(owner_id) VALUES ('clarification-router')")
    with database.transaction():
        database.execute("SET LOCAL ROLE history_app")
        database.execute("SELECT set_config('app.owner_id','clarification-router',true)")
        original = database.row_factory
        database.row_factory = dict_row
        try:
            def signed(request, raw, path, operation):
                return None, operation({"conn": database, "owner": "clarification-router"})

            app = FastAPI()
            app.include_router(build_cleo_router(signed, (), lambda exc: None))
            with TestClient(app) as client:
                response = client.post("/v1/coach/turns", json={
                    "question": "۵۰ میلیون لازم دارم", "idempotency_key": "slice22-router",
                    "conversation_id": None,
                })
            assert response.status_code == 200
            assert response.json()["widgets"][0]["kind"] == "clarification"
            assert latest_snapshot(database, "clarification-router") is None
        finally:
            database.row_factory = original
