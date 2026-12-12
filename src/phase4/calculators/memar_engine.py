"""Deterministic calculations for the Memar financial worksheets."""

from fractions import Fraction
from unicodedata import category

from src.phase4.calculators.currency import normalize_toman


DEFAULTS = {
    "memar_emergency_rate_pct": 10,
    "memar_savings_rate_initial_pct": 5,
    "memar_savings_rate_post_emergency_pct": 15,
    "memar_giving_rate_pct": 5,
    "memar_emergency_months_min": 3,
    "memar_emergency_months_max": 9,
    "memar_emergency_months_default": 6,
    "memar_housing_debt_cap_pct": 50,
    "memar_opportunity_cost_annual_rate_pct": 30,
}
MONTHS = tuple(key for key in DEFAULTS if "_months_" in key)


def validate_rules(values, *, complete=False):
    for key, value in values.items():
        low, high = (3, 9) if key in MONTHS else (0, 100)
        if key not in DEFAULTS or type(value) is not int or not low <= value <= high:
            raise ValueError(f"invalid financial rule: {key}")
    if complete:
        low, high, default = (values[key] for key in MONTHS)
        if not low <= default <= high:
            raise ValueError("emergency month bounds must include the default")


def configured_rules(values=None):
    try:
        rules = {**DEFAULTS, **(values or {})}
        validate_rules(rules, complete=True)
        return rules
    except (TypeError, ValueError):
        return dict(DEFAULTS)


def _percent(part, whole):
    return round(Fraction(100 * part, whole), 2) if whole else None


def _pct(part, whole):
    value = _percent(part, whole)
    return float(value) if value is not None else None


def _amount(amount, rate):
    return int(amount * rate + Fraction(1, 2))


def financial_summary(snapshot, details=None, settings=None):
    rules = configured_rules(settings)
    details = details or {}
    income = snapshot["monthly_income_toman"]
    expenses = snapshot["monthly_expenses_toman"]
    months = details.get("emergency_months_target") or rules["memar_emergency_months_default"]
    months = min(rules["memar_emergency_months_max"], max(months, rules["memar_emergency_months_min"]))
    emergency = details.get("emergency_fund_balance", snapshot["emergency_fund_toman"])
    savings = details.get("savings_fund_balance", 0)
    giving = details.get("giving_fund_balance", 0)
    target = expenses * months
    complete = target > 0 and emergency >= target
    rates = {
        "emergency": 0 if complete else rules["memar_emergency_rate_pct"],
        "savings": rules["memar_savings_rate_post_emergency_pct" if complete else "memar_savings_rate_initial_pct"],
        "giving": rules["memar_giving_rate_pct"],
    }
    suggested = {key: _amount(income, Fraction(rate, 100)) for key, rate in rates.items()}
    assets = details.get("assets_json", [])
    debts = details.get("debts_json", [])
    cash = sum(item["amount"] for item in details.get("cash_items_json", []))
    assets_total = sum(item["amount"] for item in assets)
    income_assets = sum(item["amount"] for item in assets if item["is_income_generating"])
    insured_assets = sum(item["amount"] for item in assets if item["is_insured"])
    debt_total = sum(item["balance"] for item in debts)
    needs = details.get("monthly_needs_amount", 0)
    wants = details.get("monthly_wants_amount", 0)
    rent = details.get("monthly_housing_rent", 0)
    # An itemized debt schedule replaces the legacy installment aggregate.
    installments = sum(item["monthly_installment"] for item in debts) if debts else snapshot["monthly_installments_toman"]
    funding = sum(suggested.values())
    pieces = {"needs": needs, "wants": wants, "funds": funding}
    cap = rules["memar_housing_debt_cap_pct"]
    return {
        "rules": rules,
        "three_funds": {
            "emergency_months_target": months, "emergency_target": str(target),
            "is_emergency_complete": complete,
            "emergency_progress_pct": _pct(min(emergency, target), target),
            "balances": {"emergency": str(emergency), "savings": str(savings), "giving": str(giving)},
            "monthly_rates_pct": rates, "monthly_contributions": {key: str(value) for key, value in suggested.items()},
        },
        "balance_sheet": {
            "cash_total": str(cash), "funds_total": str(emergency + savings + giving),
            "assets_total": str(assets_total), "debts_total": str(debt_total),
            "net_worth": str(cash + emergency + savings + giving + assets_total - debt_total),
            "income_generating_ratio_pct": _pct(income_assets, assets_total),
            "insured_assets_ratio_pct": _pct(insured_assets, assets_total),
        },
        "budget_circle": {
            "amounts": {key: str(value) for key, value in pieces.items()},
            "shares_of_income_pct": {key: _pct(value, income) for key, value in pieces.items()},
            "shares_of_expenses_pct": {key: _pct(value, expenses) for key, value in pieces.items()},
            "shares_of_allocated_pct": {key: _pct(value, sum(pieces.values())) for key, value in pieces.items()},
            "housing_and_installments": str(rent + installments),
            "housing_debt_ratio_pct": _pct(rent + installments, income), "housing_debt_cap_pct": cap,
            "is_over_housing_debt_cap": bool(income and 100 * (rent + installments) > cap * income),
        },
    }


def purchase_filter(payload, settings=None):
    annual = configured_rules(settings)["memar_opportunity_cost_annual_rate_pct"]
    amount = payload["amount"]
    recommendation = (
        "decline" if not payload["really_need"] else
        "defer" if not payload["need_now"] else
        "consider_alternative" if payload["has_alternative"] else "buy"
    )
    rate = Fraction(100 + annual, 100)
    return {"recommendation": recommendation, "annual_rate_pct": annual,
            "opportunity_cost": {str(year): str(_amount(amount, rate**year - 1)) for year in (1, 3, 5)},
            "alternative_future_value": {str(year): str(_amount(amount, rate**year)) for year in (1, 3, 5)}}


def fields(payload, keys, optional=()):
    if not isinstance(payload, dict) or not set(keys) <= payload.keys() or payload.keys() - set(keys) - set(optional):
        raise ValueError("ساختار ورودی معتبر نیست.")


def text(value, limit, *, required=False):
    if (not isinstance(value, str) or len(value) > limit or required and not value.strip()
            or any(category(char) == "Cs" or category(char) == "Cc" and char != "\n" for char in value)):
        raise ValueError("متن ورودی معتبر نیست.")
    return value.strip()


def money(value, unit="toman"):
    amount = normalize_toman(value, unit)
    if amount < 0:
        raise ValueError("مبلغ باید نامنفی باشد.")
    return amount


def boolean(value):
    if type(value) is not bool:
        raise ValueError("مقدار باید بله یا خیر باشد.")
    return value


def items(value):
    if not isinstance(value, list) or len(value) > 50:
        raise ValueError("فهرست ورودی معتبر نیست.")
    return value


def read_rules(conn):
    result = conn.execute("SELECT coach_l1.memar_rules() AS rules").fetchone()
    return configured_rules(result["rules"])
