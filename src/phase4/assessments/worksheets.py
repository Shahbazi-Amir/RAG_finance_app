"""Owner-scoped worksheets and conversion to existing action tasks."""

from hashlib import sha256
import json
from uuid import UUID

from src.phase4.actions.service import worksheet_action
from src.phase4.calculators.memar_engine import boolean, fields, items, money, purchase_filter, read_rules, text


TYPES = ("purchase_filter", "investment_charter", "risk_insurance_checklist", "money_beliefs")
_COLUMNS = "id, worksheet_type, title, payload_json, computed_summary_json, status, created_at, updated_at"


class WorksheetNotFound(Exception):
    pass


def _content(kind, payload, config):
    if kind == "purchase_filter":
        prompts = ("really_need", "need_now", "has_alternative")
        fields(payload, {*prompts, "amount"}, {"opportunity_note"})
        data = {key: boolean(payload[key]) for key in prompts}
        data["amount"] = money(payload["amount"])
        data["opportunity_note"] = text(payload.get("opportunity_note", ""), 1000)
        return data, purchase_filter(data, config)
    if kind == "investment_charter":
        fields(payload, {"goal", "strategy", "risk_plan", "actions"})
        data = {key: text(payload[key], 1500) for key in ("goal", "strategy", "risk_plan")}
        data["actions"] = [text(item, 160, required=True) for item in items(payload["actions"])]
        return data, {"item_count": len(data["actions"]), "completed_steps": sum(
            bool(data[key]) for key in ("goal", "strategy", "risk_plan", "actions")
        )}
    if kind == "risk_insurance_checklist":
        fields(payload, {"assets"})
        assets = []
        for asset in items(payload["assets"]):
            fields(asset, {"title", "is_insured"}, {"risk_insurance_plan"})
            assets.append({"title": text(asset["title"], 125, required=True),
                           "is_insured": boolean(asset["is_insured"]),
                           "risk_insurance_plan": text(asset.get("risk_insurance_plan", ""), 500)})
        return {"assets": assets}, {"item_count": len(assets),
                                   "uninsured_count": sum(not asset["is_insured"] for asset in assets)}
    fields(payload, {"beliefs"})
    beliefs = []
    for item in items(payload["beliefs"]):
        fields(item, {"belief", "replacement", "practice"})
        beliefs.append({key: text(value, 500, required=key == "belief") for key, value in item.items()})
    return {"beliefs": beliefs}, {"item_count": len(beliefs)}


def _query(conn, owner, ident):
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM coach_l1.user_worksheets WHERE user_id=%s AND id=%s",
        (owner, UUID(ident)),
    ).fetchone()
    if row is None:
        raise WorksheetNotFound()
    return row


def public_worksheet(row):
    if row["worksheet_type"] != "purchase_filter":
        return row
    return {**row, "payload_json": {**row["payload_json"], "amount": str(row["payload_json"]["amount"])}}


def list_worksheets(conn, owner, kind=None):
    if kind is not None and kind not in TYPES:
        raise ValueError("نوع کاربرگ معتبر نیست.")
    rows = conn.execute(
        f"""SELECT {_COLUMNS} FROM coach_l1.user_worksheets
            WHERE user_id=%s AND (%s::text IS NULL OR worksheet_type=%s)
            ORDER BY updated_at DESC,id""", (owner, kind, kind),
    ).fetchall()
    return [public_worksheet(row) for row in rows]


def save_worksheet(conn, owner, payload, ident=None):
    fields(payload, {"worksheet_type", "title", "payload_json"}, {"status"})
    kind, status = payload["worksheet_type"], payload.get("status", "draft")
    if kind not in TYPES or status not in ("draft", "active", "completed"):
        raise ValueError("نوع یا وضعیت کاربرگ معتبر نیست.")
    title = text(payload["title"], 160, required=True)
    data, summary = _content(kind, payload["payload_json"], read_rules(conn) if kind == "purchase_filter" else None)
    if ident:
        row = conn.execute(
            f"""UPDATE coach_l1.user_worksheets SET title=%s,payload_json=%s::jsonb,
                 computed_summary_json=%s::jsonb,status=%s,updated_at=clock_timestamp()
                 WHERE user_id=%s AND id=%s AND worksheet_type=%s RETURNING {_COLUMNS}""",
            (title, json.dumps(data), json.dumps(summary), status, owner, UUID(ident), kind),
        ).fetchone()
        if row is None:
            raise WorksheetNotFound()
    else:
        row = conn.execute(
            f"""INSERT INTO coach_l1.user_worksheets
                (user_id,worksheet_type,title,payload_json,computed_summary_json,status)
                VALUES (%s,%s,%s,%s::jsonb,%s::jsonb,%s) RETURNING {_COLUMNS}""",
            (owner, kind, title, json.dumps(data), json.dumps(summary), status),
        ).fetchone()
    return public_worksheet(row)


def to_actions(conn, owner, ident):
    row = _query(conn, owner, ident)
    data, kind = row["payload_json"], row["worksheet_type"]
    if kind == "investment_charter":
        titles = data["actions"]
    elif kind == "risk_insurance_checklist":
        titles = ["بررسی پوشش بیمهٔ " + asset["title"] for asset in data["assets"] if not asset["is_insured"]]
    else:
        raise ValueError("این نوع کاربرگ اقدام قابل تبدیل ندارد.")
    return [worksheet_action(conn, owner, title, "worksheet:" + ident + ":" + sha256(title.encode()).hexdigest())
            for title in dict.fromkeys(title.replace("\n", " ") for title in titles)]
