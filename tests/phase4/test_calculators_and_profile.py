from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from fractions import Fraction
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from apps.api import product_session_api
from src.phase4.calculators.config import load_formula
from src.phase4.calculators.currency import format_toman, normalize_toman
from src.phase4.calculators.health import calc_financial_health


@pytest.mark.parametrize(("amount", "unit", "expected"), [
    ("۲۰٬۰۰۰٬۰۰۰ تومان", "rial", 20_000_000),
    ("٢٠,٠٠٠,٠٠٠ ريال", "toman", 2_000_000),
    ("1 200 000", "rial", 120_000),
    ("۲٫۵ میلیارد", "toman", 2_500_000_000),
    ("۲ میلیون ریال", "toman", 200_000),
    ("1_000", "toman", 1000),
    (15, "rial", 2),
    ("-۱۵ ریال", "toman", -2),
])
def test_currency_normalization(amount, unit, expected):
    assert normalize_toman(amount, unit) == expected


@pytest.mark.parametrize("amount", [True, 1.1, "1,23", "NaN", "۱e۹", "۱ دلار", "۹" * 30])
def test_invalid_amount(amount):
    with pytest.raises(ValueError):
        normalize_toman(amount)


def test_persian_toman_display():
    assert format_toman(20_000_000) == "۲۰ میلیون تومان"
    assert format_toman(-2_501_000_005) == "منفی ۲ میلیارد و ۵۰۱ میلیون و ۵ تومان"
    assert format_toman(0) == "۰ تومان"


def test_financial_health_metrics_and_gaps():
    result = calc_financial_health(20_000_000, 10_000_000, 4_000_000, 42_000_000)
    assert result == {
        "formula_version": "1.0.0", "dti": 0.2, "savings_rate": 0.3,
        "emergency_coverage_months": 3.0, "score": 100, "status": "سبز",
        "gaps": {"installment_reduction_toman": 0, "monthly_savings_shortfall_toman": 0,
                 "emergency_fund_shortfall_toman": 0},
    }
    result = calc_financial_health(20_000_000, 12_000_000, 9_000_000, 21_000_000)
    assert result["dti"] == 0.45
    assert result["savings_rate"] == -0.05
    assert result["score"] == 40
    assert result["status"] == "قرمز"
    assert result["gaps"] == {
        "installment_reduction_toman": 2_000_000,
        "monthly_savings_shortfall_toman": 5_000_000,
        "emergency_fund_shortfall_toman": 42_000_000,
    }


@pytest.mark.parametrize("income", [0, -1])
def test_nonpositive_income(income):
    result = calc_financial_health(income, 10, 5, 0)
    assert result["dti"] is result["savings_rate"] is None
    assert result["score"] == 0
    assert result["status"] == "قرمز"
    assert result["gaps"]["monthly_savings_shortfall_toman"] == 15
    assert calc_financial_health(income, -10, -5, -2)["emergency_coverage_months"] is None


def test_formula_can_change_weight_and_threshold_without_code(tmp_path):
    path = tmp_path / "formula.json"
    path.write_text(json.dumps({
        "formula_version": "test-version",
        "thresholds": {"dti": 0.4, "savings_rate": 0.1, "emergency_months": 2,
                       "green_score": 90, "yellow_score": 60},
        "weights": {"dti": 0, "savings_rate": 0, "emergency_months": 1},
    }))
    formula = load_formula(path)
    assert formula.dti == Fraction(2, 5)
    result = calc_financial_health(20, 10, 0, 15, formula=formula)
    assert (result["formula_version"], result["score"], result["status"]) == (
        "test-version", 75, "زرد")


def test_018_migration_uses_owner_fk_and_forced_rls():
    migrations = Path(__file__).resolve().parents[2] / "infra/postgres/migrations"
    up = " ".join((migrations / "018_financial_snapshots.up.sql").read_text().lower().split())
    assert "references auth_l1.owners(owner_id) on delete cascade" in up
    assert "primary key (owner_id, id)" in up
    for field in ("monthly_income", "monthly_expenses", "monthly_installments", "emergency_fund"):
        assert f"{field}_toman bigint not null check ({field}_toman >= 0)" in up
    for clause in ("enable", "force"):
        assert f"alter table coach_l1.financial_snapshots {clause} row level security" in up
    assert "create policy owner_only on coach_l1.financial_snapshots to history_app" in up
    owner_check = "(owner_id = nullif(current_setting('app.owner_id',true),''))"
    assert f"using {owner_check} with check {owner_check}" in up
    assert "grant select, insert on coach_l1.financial_snapshots to history_app" in up
    assert "computed_metrics jsonb not null" in up
    assert "drop table if exists coach_l1.financial_snapshots" in (
        migrations / "018_financial_snapshots.down.sql").read_text().lower()


def test_product_profile_requires_signed_session():
    with TestClient(product_session_api.app) as client:
        for response in (client.get("/v1/profile"), client.post("/v1/profile", json={})):
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"


def test_product_profile_saves_and_reads_authenticated_snapshot(monkeypatch):
    conn = Mock()
    verifier = Mock()
    verifier.verify.return_value = Mock(session_ref="test-session")
    monkeypatch.setattr(product_session_api, "session_ref_digest", lambda _: "digest")
    monkeypatch.setattr(product_session_api, "_config", lambda: verifier)
    monkeypatch.setattr(product_session_api, "_conn", lambda _: nullcontext(conn))
    monkeypatch.setattr(product_session_api, "assertion_from_asgi_headers", lambda _: "test-assertion")
    admission = []

    @contextmanager
    def protected_transaction(connection, **bound_request):
        assert connection is conn
        admission.append(bound_request)
        yield "owner-a"

    monkeypatch.setattr(product_session_api, "protected_transaction", protected_transaction)
    snapshots = {}

    def execute(sql, params):
        if sql.startswith("INSERT"):
            owner, income, expenses, installments, fund, unit, version, metrics = params
            assert owner == "owner-a"
            now = datetime.now(timezone.utc)
            snapshots[owner] = {
                "id": 1, "monthly_income_toman": income, "monthly_expenses_toman": expenses,
                "monthly_installments_toman": installments, "emergency_fund_toman": fund,
                "currency_input_unit": unit, "formula_version": version,
                "computed_metrics": json.loads(metrics), "created_at": now, "updated_at": now,
            }
        else:
            assert params == ("owner-a",)
            assert "WHERE owner_id = %s ORDER BY id DESC LIMIT 1" in sql
        return Mock(fetchone=lambda: snapshots.get(params[0]))

    conn.execute.side_effect = execute
    payload = {"monthly_income": "۲۰۰ میلیون", "monthly_expenses": "۱۰ میلیون تومان",
               "monthly_installments": "۴۰ میلیون", "emergency_fund": "۴۲۰ میلیون",
               "currency_input_unit": "ریال"}
    with TestClient(product_session_api.app) as client:
        assert client.get("/v1/profile").json() == {"snapshot": None}
        response = client.post("/v1/profile", json=payload)
        assert response.status_code == 201
        assert response.headers["cache-control"] == "no-store"
        snapshot = response.json()["snapshot"]
        assert snapshot["monthly_income_toman"] == 20_000_000
        assert snapshot["currency_input_unit"] == "rial"
        assert snapshot["computed_metrics"]["score"] == 100
        assert client.get("/v1/profile").json() == response.json()
        assert client.post("/v1/profile", json={**payload, "owner_id": "other"}).status_code == 422
        assert client.post("/v1/profile", json={**payload, "monthly_income": "-۱ تومان"}).status_code == 422
    assert conn.execute.call_count == 3
    assert admission[1]["method"] == "POST"
    assert admission[1]["raw_path"] == b"/v1/profile"
    assert json.loads(admission[1]["body"]) == payload
