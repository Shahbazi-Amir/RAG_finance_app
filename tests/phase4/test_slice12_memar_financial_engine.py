"""Memar financial rules, private worksheets and chat card integration."""

from contextlib import contextmanager
import json

import pytest

from src.phase4.admin.service import settings
from src.phase4.assessments.context import attach_memar_card
from src.phase4.calculators.memar_engine import DEFAULTS, financial_summary, purchase_filter
from src.phase4.orchestrator.cards import build_presentation, project_ui_cards
from src.phase4.orchestrator.router import Orchestrator
from src.phase4.release.migrations import MIGRATION_DIR, MIGRATIONS, run_migrations
from test_slice10_assessment_packs import database  # noqa: F401
from test_slice7_eval_and_e2e import stack  # noqa: F401


SNAPSHOT = {"monthly_income_toman": 1000, "monthly_expenses_toman": 500,
            "monthly_installments_toman": 900, "emergency_fund_toman": 2000}
DETAILS = {"emergency_fund_balance": 2999, "savings_fund_balance": 500, "giving_fund_balance": 100,
           "monthly_housing_rent": 280, "monthly_needs_amount": 300, "monthly_wants_amount": 200,
           "cash_items_json": [{"amount": 700}],
           "assets_json": [
               {"amount": 3000, "is_income_generating": True, "is_insured": False},
               {"amount": 1000, "is_income_generating": False, "is_insured": True},
           ],
           "debts_json": [{"balance": 500, "monthly_installment": 240}]}


def test_funds_switch_at_target_and_revert():
    before = financial_summary(SNAPSHOT, DETAILS)["three_funds"]
    at = financial_summary(SNAPSHOT, {**DETAILS, "emergency_fund_balance": 3000})["three_funds"]
    assert before["emergency_target"] == "3000"
    assert before["emergency_progress_pct"] < 100 and not before["is_emergency_complete"]
    assert before["monthly_rates_pct"] == {"emergency": 10, "savings": 5, "giving": 5}
    assert at["is_emergency_complete"] and at["emergency_progress_pct"] == 100
    assert at["monthly_rates_pct"] == {"emergency": 0, "savings": 15, "giving": 5}
    assert financial_summary(SNAPSHOT, DETAILS)["three_funds"] == before


def test_net_worth_ratios_and_housing_without_double_counting():
    output = financial_summary(SNAPSHOT, DETAILS)
    assert output["balance_sheet"]["net_worth"] == "7799"
    assert output["balance_sheet"]["income_generating_ratio_pct"] == 75
    assert output["balance_sheet"]["insured_assets_ratio_pct"] == 25
    assert output["budget_circle"]["housing_debt_ratio_pct"] == 52
    assert output["budget_circle"]["is_over_housing_debt_cap"]
    assert output["budget_circle"]["shares_of_income_pct"] == {"needs": 30, "wants": 20, "funds": 20}
    zero = financial_summary({**SNAPSHOT, "monthly_income_toman": 0}, DETAILS)["budget_circle"]
    assert zero["housing_debt_ratio_pct"] is None and not zero["is_over_housing_debt_cap"]


@pytest.mark.parametrize("answers,expected", [
    ((False, True, False), "decline"), ((True, False, True), "defer"),
    ((True, True, True), "consider_alternative"), ((True, True, False), "buy"),
])
def test_purchase_recommendations_and_compound_opportunity_cost(answers, expected):
    result = purchase_filter(dict(zip(("really_need", "need_now", "has_alternative"), answers), amount=1000))
    assert result["recommendation"] == expected
    assert result["opportunity_cost"] == {"1": "300", "3": "1197", "5": "2713"}


@pytest.mark.parametrize("kind", ["purchase_filter_card", "three_funds_card", "investment_charter_card"])
@pytest.mark.parametrize("route_first", [False, True])
def test_tool_selected_chat_cards(monkeypatch, kind, route_first):
    from src.phase4.assessments import context

    class Connection:
        def execute(self, query, parameters):
            assert parameters == ("reader",)

        @contextmanager
        def transaction(self):
            yield

    @contextmanager
    def open_conn(scope):
        assert scope == "history"
        yield Connection()

    def summary(conn, owner):
        assert owner == "reader"
        return {"summary": financial_summary(SNAPSHOT, {**DETAILS, "emergency_fund_balance": 3000}),
                "rules": DEFAULTS}

    monkeypatch.setattr(context, "memar_summary", summary)
    router = Orchestrator(model="test", transport=lambda *_: json.dumps({
        "action": "CALL_RAG", "intent": "FINANCIAL_KB", "standalone_query": "پرسش مالی", "memar_card": kind,
    }), rewrite_follow_up=lambda *args: "")
    question = "پرسش مالی دربارهٔ تصمیم من"
    if route_first:
        assert router.route(question).memar_card == kind
    presentation = attach_memar_card(build_presentation(), open_conn, "reader", question)
    if not route_first:
        assert router.route(question).memar_card == kind
    [card] = project_ui_cards(presentation.ui_cards)
    assert card["kind"] == kind
    if kind == "three_funds_card":
        assert card["rates_pct"]["savings"] == 15
    with_private_data = {**card, "bank_account": "private"}
    assert project_ui_cards([with_private_data]) == []


def test_postgres_memar_profile_worksheets_and_review(database):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row

    from apps.api.product_session_api import build_admin_router, build_profile_router
    from apps.api.routers.memar import build_memar_router
    from apps.api.routers.reviews import build_reviews_router

    assert run_migrations(database).applied == MIGRATIONS
    assert run_migrations(database).already_applied == MIGRATIONS
    migration = (MIGRATION_DIR / "025_phase4_memar_financial_engine.sql").read_text()
    database.execute(migration)
    database.execute("""
        INSERT INTO auth_l1.owners VALUES ('worksheet-reviewer');
        INSERT INTO coach_l1.organizations(name,slug) VALUES ('Test','memar-test');
        INSERT INTO coach_l1.organization_members(org_id,user_id,role)
        SELECT id,'administrator','admin' FROM coach_l1.organizations
        UNION ALL SELECT id,'worksheet-reviewer','specialist' FROM coach_l1.organizations;
    """)

    @contextmanager
    def as_owner(owner):
        with database.transaction():
            database.execute("SET LOCAL ROLE history_app")
            database.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
            with database.cursor(row_factory=dict_row) as cursor:
                class Connection:
                    def execute(self, query, params=()):
                        return cursor.execute(query, params)
                yield Connection()

    def signed(request, raw, path, action, **kwargs):
        assert request.scope["raw_path"] == path
        actor = request.headers.get("x-test-owner", "reader")
        with as_owner(actor) as conn:
            return None, action({"conn": conn, "owner": actor})

    app = FastAPI()
    for builder in (build_memar_router, build_reviews_router, build_admin_router, build_profile_router):
        app.include_router(builder(signed, (), None))
    extended = "/v1/profile/memar-summary"
    worksheets = "/v1/worksheets"
    admin = {"x-test-owner": "administrator"}
    old_profile = {"monthly_income": 1000, "monthly_expenses": 500, "monthly_installments": 900,
                   "emergency_fund": 2999, "currency_input_unit": "toman"}
    with TestClient(app) as client:
        assert client.get(extended).json()["summary"] is None
        response = client.post("/v1/profile", json=old_profile)
        assert response.status_code in (200, 201), response.text
        assert client.get(extended).json()["summary"]["three_funds"]["balances"]["emergency"] == "2999"
        extended_profile = {**old_profile, **DETAILS,
                            "cash_items_json": [{"title": "حساب خصوصی", "amount": 700}],
                            "assets_json": [
                                {**row, "title": f"دارایی {i}", "asset_class": "سرمایه"}
                                for i, row in enumerate(DETAILS["assets_json"])
                            ],
                            "debts_json": [{**DETAILS["debts_json"][0], "title": "قرض"}]}
        response = client.post("/v1/profile", json=extended_profile)
        assert response.status_code in (200, 201), response.text
        summary = client.get(extended).json()["summary"]
        assert summary["balance_sheet"]["net_worth"] == "7799" and summary["budget_circle"]["is_over_housing_debt_cap"]
        response = client.put(extended, json={**extended_profile, "emergency_fund_balance": 3000})
        assert response.status_code == 200 and response.json()["summary"]["three_funds"]["monthly_rates_pct"]["savings"] == 15
        response = client.post("/v1/profile", json={**old_profile, "emergency_fund": 3000})
        assert response.status_code in (200, 201)
        assert client.get(extended).json()["profile"]["cash_items_json"][0]["title"] == "حساب خصوصی"

        assert client.put("/v1/admin/settings", headers=admin, json={
            "memar_savings_rate_post_emergency_pct": 19, "memar_housing_debt_cap_pct": 60,
            "memar_opportunity_cost_annual_rate_pct": 10,
        }).status_code == 200
        assert client.put("/v1/admin/settings", headers=admin, json={"memar_emergency_months_min": 8}).status_code == 422
        summary = client.get(extended).json()["summary"]
        assert summary["three_funds"]["monthly_rates_pct"]["savings"] == 19
        assert not summary["budget_circle"]["is_over_housing_debt_cap"]
        database.execute(migration)
        assert client.get(extended).json()["rules"]["memar_savings_rate_post_emergency_pct"] == 19

        contents = {
            "purchase_filter": {"really_need": True, "need_now": True, "has_alternative": False, "amount": "1000"},
            "investment_charter": {"goal": "private-person@example.test", "strategy": "پژوهش",
                                   "risk_plan": "ثبت ریسک", "actions": ["مرور برنامهٔ ماهانه"]},
            "risk_insurance_checklist": {"assets": [{"title": "خانه", "is_insured": False}]},
            "money_beliefs": {"beliefs": [{"belief": "باور", "replacement": "جایگزین", "practice": "تمرین"}]},
        }
        records = {}
        for kind, body in contents.items():
            payload = {"worksheet_type": kind, "title": "کاربرگ " + kind, "payload_json": body}
            created = client.post(worksheets, json=payload)
            assert created.status_code == 201, created.text
            item = created.json()["item"]
            records[kind] = item
            changed = client.put(worksheets + "/" + item["id"], json={**payload, "status": "active"})
            assert changed.status_code == 200, changed.text
            assert changed.json()["item"]["status"] == "active"
            [listing] = client.get(worksheets, params={"worksheet_type": kind}).json()["items"]
            assert listing["id"] == item["id"]
            assert client.put(worksheets + "/" + item["id"], headers={"x-test-owner": "other"}, json=payload).status_code == 404

        assert records["purchase_filter"]["computed_summary_json"]["opportunity_cost"]["1"] == "100"
        for kind in ("investment_charter", "risk_insurance_checklist"):
            target = worksheets + "/" + records[kind]["id"] + "/to-actions"
            first = client.post(target, json={})
            assert first.status_code == 200, first.text
            assert len(first.json()["items"]) == 1
            assert client.post(target, json={}).json() == first.json()
        ident = records["investment_charter"]["id"]
        payload = {"source_type": "worksheet", "source_id": ident}
        assert client.post("/v1/reviews/request", headers={"x-test-owner": "other"}, json=payload).status_code == 404
        case = client.post("/v1/reviews/request", json=payload)
        assert case.status_code == 201, case.text
        detail = client.get("/v1/specialist/reviews/" + case.json()["case_code"],
                            headers={"x-test-owner": "worksheet-reviewer"}).json()
        assert detail["anonymized_payload_json"]["worksheet_type"] == "investment_charter"
        assert detail["anonymized_payload_json"]["item_count"] == 1
        assert detail["anonymized_payload_json"]["completed_steps"] == 4
        assert "private-person@example.test" not in json.dumps(detail) and ident not in json.dumps(detail)

    assert database.execute("SELECT count(*) FROM coach_l1.audit_logs WHERE action='memar_settings_changed'").fetchone() == (1,)
    assert run_migrations(database).applied == ()


@pytest.mark.parametrize("kind", ["purchase_filter_card", "three_funds_card"])
def test_signed_chat_poll_returns_memar_card(stack, monkeypatch, kind):
    from fastapi.testclient import TestClient

    from src.phase4.assessments import context
    from test_slice7_eval_and_e2e import SEND, _poll, api

    _, dispatch = stack
    dispatch.orchestrator = Orchestrator(model="test", transport=lambda *_: json.dumps({
        "action": "CALL_RAG", "intent": "FINANCIAL_KB", "standalone_query": "پرسش مالی", "memar_card": kind,
    }), rewrite_follow_up=lambda *args: "")
    dispatch._exchange.side_effect = lambda payload, timeout: {
        "attempt_id": payload["attempt_id"], "source": {"question": payload["question"]},
    }
    dispatch.generate.return_value = {"outcome": "NO_ANSWER", "claims": [], "issues": []}
    monkeypatch.setattr(context, "memar_summary", lambda *args: {
        "rules": DEFAULTS, "summary": financial_summary(SNAPSHOT, {**DETAILS, "emergency_fund_balance": 3000}),
    })

    with TestClient(api.app, headers={"x-test-session": "session-one"}) as client:
        assert client.post("/v1/profile", json={
            "monthly_income": 12345678, "monthly_expenses": 4500000, "monthly_installments": 2500000,
            "emergency_fund": 84000000, "currency_input_unit": "toman",
        }).status_code == 201
        assert client.post("/v1/messages", json=SEND).status_code == 202
        wire = _poll(client)
    assert wire["ui_cards"][0]["kind"] == kind
    assert "ui_cards" not in dispatch._exchange.call_args.args[0]
    if kind == "three_funds_card":
        assert wire["ui_cards"][0]["rates_pct"]["savings"] == 15
