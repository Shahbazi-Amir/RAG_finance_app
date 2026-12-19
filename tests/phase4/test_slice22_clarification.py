"""Financial declarations and conversation-scoped clarification."""
import pytest
from psycopg.rows import dict_row

from src.phase4.calculators.ledger_parser import (
    LedgerEvent, parse_financial_declaration, parse_financial_declarations, parse_ledger_event,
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
            save_snapshot(database, owner, {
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
            assert direct["clarification"]["kind"] == "conflict"
            assert latest_snapshot(database, owner)["monthly_income_toman"] == 35_000_000

            first = turn("بدهی من صد میلیونه", "debt-1")
            cid = first["history"]["conversation_id"]
            assert first["widgets"][0]["options"] == ["قرض شخصی", "وام بانکی", "بدهی خرید و چک", "قسطی است"]
            assert turn("قرض شخصی", "unrelated") is None
            result = turn("قرض شخصی", "debt-2", cid)
            assert result["widgets"][0]["new_toman"] == "100000000"
            assert "clarification" not in result
            assert turn("قرض شخصی", "debt-2", cid) == result
            profile = memar_summary(database, owner)["profile"]
            assert any(row["title"] == "بدهی بابت قرض شخصی" and row["balance"] == "100000000"
                       and row["monthly_installment"] == "0" for row in profile["debts_json"])
            assert profile["monthly_installments"] == "8000000"

            first = turn("قرض دارم ۲۰ میلیون", "loan-1", cid)
            assert first["clarification"]["kind"] == "debt"
            follow = turn("قسطی است", "loan-2", cid)
            assert follow["clarification"]["kind"] == "installment"
            result = turn("قسط ماهانه‌اش ۲ میلیون", "loan-3", cid)
            assert "clarification" not in result
            profile = memar_summary(database, owner)["profile"]
            assert any(row["title"] == "بدهی بابت تعهد قسطی" and row["balance"] == "20000000"
                       and row["monthly_installment"] == "2000000" for row in profile["debts_json"])
            assert profile["monthly_installments"] == "10000000"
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
            conflict = turn("هزینه ضروری ماهانه", "expense-2", cid)
            assert conflict["clarification"]["kind"] == "conflict"
            assert latest_snapshot(database, owner)["monthly_expenses_toman"] == 15_000_000
            assert turn("جایگزین مقدار قبلی شود (بازنویسی)", "expense-3", cid)["widgets"][0]["new_toman"] == "50000000"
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

    run_migrations(database)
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
                first = response.json()
                assert first["widgets"][0]["kind"] == "clarification"
                assert latest_snapshot(database, "clarification-router") is None
                save_snapshot(database, "clarification-router", {
                    "monthly_income": "10000000", "monthly_expenses": "0", "monthly_installments": "0",
                    "emergency_fund": "0", "currency_input_unit": "toman",
                })
                response = client.post("/v1/coach/turns", json={
                    "question": "بدهی و قرض", "idempotency_key": "slice22-router-choice",
                    "conversation_id": first["history"]["conversation_id"],
                    "clarification_message_id": first["history"]["message_id"],
                })
                assert response.status_code == 200
                second = response.json()
                assert second["clarification"]["kind"] == "debt"
                response = client.post("/v1/coach/turns", json={
                    "question": "وام بانکی", "idempotency_key": "slice22-router-bank",
                    "conversation_id": second["history"]["conversation_id"],
                    "clarification_message_id": second["history"]["message_id"],
                })
                assert response.status_code == 200
                assert response.json()["widgets"][0]["new_toman"] == "50000000"
                assert memar_summary(database, "clarification-router")["profile"]["debts_json"][0]["title"] == "بدهی بابت وام بانکی"
        finally:
            database.row_factory = original


MULTI = "ببین بدهی من صد میلیونه ۴۰ میلیون لازم دارم هزینه‌های اصلی من سی میلیون هست و درآمدم هم سی میلیون"


def test_multi_item_parser():
    assert parse_financial_declarations(MULTI) == (
        LedgerEvent("debt", 100_000_000), LedgerEvent("need", 40_000_000),
        LedgerEvent("monthly_expenses", 30_000_000, essential=True),
        LedgerEvent("monthly_income", 30_000_000),
    )
    assert parse_financial_declarations("حقوقم ۱۰ میلیون، خرجم پنج میلیون و پس‌اندازم ۲ میلیون") == (
        LedgerEvent("monthly_income", 10_000_000), LedgerEvent("monthly_expenses", 5_000_000),
        LedgerEvent("savings_balance", 2_000_000),
    )
    assert not parse_financial_declarations("قرض دارم ۲۰ میلیون، این یک مثال است")
    assert not parse_financial_declarations("درآمدم ۱۰ میلیون ثبت کن")
    assert parse_financial_declaration("بدهی من قسطی هست") == LedgerEvent("debt_installment", None)
    assert parse_financial_declaration("بدهی ماهانه‌ام ۲۰ میلیون") == LedgerEvent("debt", 20_000_000)


def test_multi_item_conflict_queue_and_bound_chips(database):
    run_migrations(database)
    database.execute("INSERT INTO auth_l1.owners(owner_id) VALUES ('multi-owner')")
    with database.transaction():
        database.execute("SET LOCAL ROLE history_app")
        database.execute("SELECT set_config('app.owner_id','multi-owner',true)")
        original = database.row_factory
        database.row_factory = dict_row
        try:
            owner = "multi-owner"
            save_snapshot(database, owner, {
                "monthly_income": "10000000", "monthly_expenses": "0", "monthly_installments": "0",
                "emergency_fund": "0", "currency_input_unit": "toman",
            })
            def send(question, key, previous=None, reference=None):
                command = {"question": question, "idempotency_key": "multi-"+key,
                           "conversation_id": previous["history"]["conversation_id"] if previous else None}
                if reference:
                    command["clarification_message_id"] = reference["history"]["message_id"]
                return coach_turn_with_receipt(database, owner, command)

            first = send(MULTI, "multi")
            assert first["clarification"]["kind"] == "debt"
            assert [w["kind"] for w in first["widgets"]] == ["snapshot_delta", "clarification"]
            assert latest_snapshot(database, owner)["monthly_expenses_toman"] == 30_000_000
            assert latest_snapshot(database, owner)["monthly_income_toman"] == 10_000_000
            second = send("وام بانکی", "bank", first, first)
            assert second["clarification"]["kind"] == "need"
            assert memar_summary(database, owner)["profile"]["debts_json"][0]["title"] == "بدهی بابت وام بانکی"
            stale = send("بدهی و قرض", "stale", second, first)
            assert stale["clarification"]["kind"] == "need"
            assert len(memar_summary(database, owner)["profile"]["debts_json"]) == 1
            third = send("هدف پس‌انداز و خرید آینده", "goal", stale, stale)
            assert third["clarification"]["kind"] == "conflict"
            assert third["clarification"]["old"] == 10_000_000
            assert third["clarification"]["amount"] == 30_000_000
            fourth = send("به مقدار قبلی اضافه شود", "add", third, third)
            assert fourth["widgets"][0]["new_toman"] == "40000000"
            assert send("به مقدار قبلی اضافه شود", "add", third, third) == fourth
            assert latest_snapshot(database, owner)["monthly_income_toman"] == 40_000_000
            conflict = send("درآمدم ۳۰ میلیون", "again", fourth)
            assert conflict["clarification"]["kind"] == "conflict"
            cancel = send("انصراف / ویرایش دستی در داشبورد", "cancel", conflict, conflict)
            assert "لغو شد" in cancel["reply"]
            assert latest_snapshot(database, owner)["monthly_income_toman"] == 40_000_000
            conflict = send("درآمدم ۳۰ میلیون", "replace-prompt", cancel)
            result = send("جایگزین مقدار قبلی شود (بازنویسی)", "replace", conflict, conflict)
            assert result["widgets"][0]["new_toman"] == "30000000"
            assert latest_snapshot(database, owner)["monthly_income_toman"] == 30_000_000

            unknown = send("قرض دارم", "unknown", result)
            ask_amount = send("بدهی خرید و چک", "purchase", unknown, unknown)
            assert ask_amount["clarification"]["kind"] == "debt_amount"
            result = send("۵ میلیون", "amount", ask_amount)
            assert result["widgets"][0]["new_toman"] == "5000000"
            assert latest_snapshot(database, owner)["monthly_installments_toman"] == 0
            explicit = send("بدهی من قسطی هست", "explicit", result)
            assert explicit["clarification"]["kind"] == "installment"
            result = send("۲ میلیون", "explicit-amount", explicit)
            assert latest_snapshot(database, owner)["monthly_installments_toman"] == 2_000_000

            # Choosing an old amount after a dashboard edit must show the fresh conflict.
            conflict = send("درآمدم ۲۰ میلیون", "fresh-conflict", result)
            profile = memar_summary(database, owner)["profile"]
            profile["monthly_income"] = "50000000"
            save_snapshot(database, owner, profile)
            refreshed = send("جایگزین مقدار قبلی شود (بازنویسی)", "fresh-check", conflict, conflict)
            assert refreshed["clarification"]["old"] == 50_000_000
            assert latest_snapshot(database, owner)["monthly_income_toman"] == 50_000_000
            result = send("جایگزین مقدار قبلی شود (بازنویسی)", "fresh-apply", refreshed, refreshed)
            assert result["widgets"][0]["new_toman"] == "20000000"
            assert latest_snapshot(database, owner)["monthly_income_toman"] == 20_000_000

            # Same debt category is also protected by the conflict gate.
            duplicate = send("بدهی من ۱۰ میلیون", "duplicate", result)
            conflict = send("وام بانکی", "duplicate-bank", duplicate, duplicate)
            assert conflict["clarification"]["old"] == 100_000_000
            result = send("به مقدار قبلی اضافه شود", "duplicate-add", conflict, conflict)
            assert result["widgets"][0]["new_toman"] == "110000000"
            assert any(row["title"] == "بدهی بابت وام بانکی" and row["balance"] == "110000000"
                       for row in memar_summary(database, owner)["profile"]["debts_json"])
        finally:
            database.row_factory = original
