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
    base_fields = {*_AMOUNT_FIELDS, "currency_input_unit"}
    if not isinstance(payload, dict) or not base_fields <= payload.keys() or payload.keys() - base_fields - set(_MEMAR_FIELDS):
        raise ValueError("invalid profile fields")
    if payload.keys() != base_fields:
        return save_memar_snapshot(conn, owner, payload)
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
        ) SELECT %s, %s, %s, %s, %s, %s, %s, %s::jsonb
        FROM (SELECT pg_advisory_xact_lock(hashtextextended(current_setting('app.owner_id', true),25))) AS snapshot_lock
        RETURNING {_SNAPSHOT_COLUMNS}""",
        (owner, *amounts, unit, metrics["formula_version"], json.dumps(metrics, ensure_ascii=False)),
    ).fetchone()


_MEMAR_SCALARS = (
    "emergency_fund_balance", "savings_fund_balance", "giving_fund_balance",
    "monthly_needs_amount", "monthly_wants_amount", "monthly_housing_rent",
)
_MEMAR_JSON = ("funds_meta_json", "cash_items_json", "assets_json", "debts_json")
_MEMAR_FIELDS = (*_MEMAR_SCALARS, "emergency_months_target", *_MEMAR_JSON)


def _details(value, unit, legacy_emergency, rules):
    import datetime

    from src.phase4.calculators.memar_engine import boolean, fields, items, money, text

    target = value.get("emergency_months_target", rules["memar_emergency_months_default"])
    if type(target) is not int or not 3 <= target <= 9:
        raise ValueError("هدف صندوق اضطراری باید ۳ تا ۹ ماه باشد.")
    out = {key: money(value[key], unit) if key in value else legacy_emergency if key == "emergency_fund_balance" else 0
           for key in _MEMAR_SCALARS}
    out["emergency_months_target"] = target
    meta = value.get("funds_meta_json", {})
    fields(meta, set(), {"emergency", "savings", "giving"})
    out["funds_meta_json"] = {}
    for kind, account in meta.items():
        fields(account, set(), {"bank", "account", "goals"})
        out["funds_meta_json"][kind] = {
            key: ([text(item, 200, required=True) for item in items(val)] if key == "goals" else text(val, 160))
            for key, val in account.items()
        }
    out["cash_items_json"] = []
    for item in items(value.get("cash_items_json", [])):
        fields(item, {"title", "amount"})
        out["cash_items_json"].append({"title": text(item["title"], 160, required=True),
                                       "amount": money(item["amount"], unit)})
    out["assets_json"] = []
    for item in items(value.get("assets_json", [])):
        fields(item, {"title", "amount", "asset_class", "is_income_generating", "is_insured"}, {"risk_insurance_plan"})
        out["assets_json"].append({
            "title": text(item["title"], 160, required=True), "amount": money(item["amount"], unit),
            "asset_class": text(item["asset_class"], 100, required=True),
            "is_income_generating": boolean(item["is_income_generating"]), "is_insured": boolean(item["is_insured"]),
            "risk_insurance_plan": text(item.get("risk_insurance_plan", ""), 500),
        })
    out["debts_json"] = []
    debt_amounts = ("received_amount", "finance_cost", "balance", "monthly_installment")
    for item in items(value.get("debts_json", [])):
        fields(item, {"title", "balance", "monthly_installment"},
               {"lender", "received_amount", "finance_cost", "remaining_installments", "settlement_date"})
        remaining = item.get("remaining_installments", 0)
        if type(remaining) is not int or not 0 <= remaining <= 1200:
            raise ValueError("تعداد اقساط باقی‌مانده معتبر نیست.")
        date = item.get("settlement_date")
        if date is not None and date != "":
            if not isinstance(date, str):
                raise ValueError("تاریخ تسویه معتبر نیست.")
            date = datetime.date.fromisoformat(date).isoformat()
        out["debts_json"].append({
            "title": text(item["title"], 160, required=True), "lender": text(item.get("lender", ""), 160),
            **{key: money(item.get(key, 0), unit) for key in debt_amounts},
            "remaining_installments": remaining, "settlement_date": date or None,
        })
    return out


def _memar_row(conn, owner):
    return conn.execute(
        f"""SELECT {_SNAPSHOT_COLUMNS},memar_details_set,{','.join(_MEMAR_FIELDS)}
            FROM coach_l1.financial_snapshots WHERE owner_id=%s ORDER BY id DESC LIMIT 1""", (owner,),
    ).fetchone()


def memar_summary(conn, owner):
    from src.phase4.calculators.memar_engine import financial_summary, read_rules

    snapshot = _memar_row(conn, owner)
    rules = read_rules(conn)
    if snapshot is None:
        return {"summary": None, "profile": None, "rules": rules}
    if snapshot["memar_details_set"]:
        details = {key: snapshot[key] for key in _MEMAR_FIELDS}
    else:
        details = _details({}, "toman", snapshot["emergency_fund_toman"], rules)
    summary = financial_summary(snapshot, details, rules)
    profile = {key: str(snapshot[key + "_toman"]) for key in _AMOUNT_FIELDS}
    profile.update({key: str(details[key]) if key in _MEMAR_SCALARS else details[key] for key in _MEMAR_FIELDS})
    for key in ("cash_items_json", "assets_json", "debts_json"):
        profile[key] = [
            {field: str(val) if field in {"amount", "received_amount", "finance_cost", "balance", "monthly_installment"}
             else val for field, val in item.items()} for item in profile[key]
        ]
    profile["currency_input_unit"] = "toman"
    return {"summary": summary, "profile": profile, "rules": rules}


def save_memar_snapshot(conn, owner, payload):
    from src.phase4.calculators.memar_engine import money, read_rules

    unit = normalize_unit(payload["currency_input_unit"])
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,25))", (owner,))
    previous = _memar_row(conn, owner)
    prior_details = {key: previous[key] for key in _MEMAR_FIELDS} if previous and previous["memar_details_set"] else {}
    amounts = [money(payload[field], unit) for field in _AMOUNT_FIELDS]
    rules = read_rules(conn)
    # Previously stored amounts are already in tomans even if the new request uses rials.
    carried = _details(prior_details, "toman", amounts[3], rules)
    inputs = {key: payload[key] for key in _MEMAR_FIELDS if key in payload}
    normalized = _details(inputs, unit, amounts[3], rules)
    details = {**carried, **{key: normalized[key] for key in inputs}}
    if "emergency_fund_balance" not in inputs:
        details["emergency_fund_balance"] = amounts[3]
    months = details["emergency_months_target"]
    if "emergency_months_target" in inputs and not rules["memar_emergency_months_min"] <= months <= rules["memar_emergency_months_max"]:
        raise ValueError("هدف صندوق اضطراری خارج از بازهٔ تنظیمات است.")
    amounts[3] = details["emergency_fund_balance"]
    if details["debts_json"]:
        amounts[2] = money(sum(item["monthly_installment"] for item in details["debts_json"]))
    metrics = calc_financial_health(*amounts)
    placeholders = ",".join("%s::jsonb" if key in _MEMAR_JSON else "%s" for key in _MEMAR_FIELDS)
    values = [json.dumps(details[key], ensure_ascii=False) if key in _MEMAR_JSON else details[key] for key in _MEMAR_FIELDS]
    return conn.execute(
        f"""INSERT INTO coach_l1.financial_snapshots
            (owner_id,monthly_income_toman,monthly_expenses_toman,monthly_installments_toman,
             emergency_fund_toman,currency_input_unit,formula_version,computed_metrics,memar_details_set,{','.join(_MEMAR_FIELDS)})
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,true,{placeholders}) RETURNING {_SNAPSHOT_COLUMNS}""",
        (owner, *amounts, unit, metrics["formula_version"], json.dumps(metrics, ensure_ascii=False), *values),
    ).fetchone()
