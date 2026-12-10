"""Persist immutable financial snapshots in the authenticated transaction."""

import json

from src.phase4.calculators.currency import normalize_toman, normalize_unit
from src.phase4.calculators.health import calc_financial_health


_AMOUNT_FIELDS = ("monthly_income", "monthly_expenses", "monthly_installments", "emergency_fund")
_SNAPSHOT_COLUMNS = """id, monthly_income_toman, monthly_expenses_toman,
    monthly_installments_toman, emergency_fund_toman, currency_input_unit,
    formula_version, computed_metrics, created_at, updated_at"""


def latest_snapshot(conn, owner):
    return conn.execute(
        f"""SELECT {_SNAPSHOT_COLUMNS} FROM coach_l1.financial_snapshots
            WHERE owner_id = %s ORDER BY id DESC LIMIT 1""", (owner,),
    ).fetchone()


def save_snapshot(conn, owner, payload):
    if not isinstance(payload, dict) or set(payload) != {*_AMOUNT_FIELDS, "currency_input_unit"}:
        raise ValueError("invalid profile fields")
    unit = normalize_unit(payload["currency_input_unit"])
    amounts = tuple(normalize_toman(payload[field], unit) for field in _AMOUNT_FIELDS)
    if any(amount < 0 for amount in amounts):
        raise ValueError("financial amounts must be nonnegative")
    metrics = calc_financial_health(*amounts)
    return conn.execute(
        f"""INSERT INTO coach_l1.financial_snapshots (
            owner_id, monthly_income_toman, monthly_expenses_toman,
            monthly_installments_toman, emergency_fund_toman, currency_input_unit,
            formula_version, computed_metrics
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)
        RETURNING {_SNAPSHOT_COLUMNS}""",
        (owner, *amounts, unit, metrics["formula_version"], json.dumps(metrics, ensure_ascii=False)),
    ).fetchone()
