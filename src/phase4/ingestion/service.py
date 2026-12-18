"""Owner-bound document staging and idempotent application of confirmed data."""

from hashlib import sha256
import json
from uuid import UUID, uuid4

from src.phase4.assessments.worksheets import save_worksheet
from src.phase4.calculators.memar_engine import fields, money
from src.phase4.ingestion import storage
from src.phase4.ingestion.tabular_parser import extract_tabular, extract_sheets
from src.phase4.ingestion.vision_adapter import extract_media
from src.phase4.orchestrator.answer_policy import strip_link_destinations
from src.phase4.profile.service import _details, memar_summary, save_snapshot


TARGETS = ("financial_snapshot", "worksheet", "specialist_review", "chat_context")
_BASE = ("monthly_income", "monthly_expenses", "monthly_installments", "emergency_fund")
_AMOUNTS = {*_BASE, "emergency_fund_balance", "savings_fund_balance", "giving_fund_balance",
            "monthly_needs_amount", "monthly_wants_amount", "monthly_housing_rent"}
_DETAILS = {"emergency_months_target", "funds_meta_json", "cash_items_json", "assets_json", "debts_json"}
_DOC = """id, original_filename, source_kind, mime_type, size_bytes, sha256_hex, exif_stripped,
          extraction_method, status, error_message, created_at, updated_at"""
_DRAFT = """id, document_id, target_type, extracted_payload_json, edited_payload_json,
            warnings_json, confidence_meta_json, status, confirmed_at, committed_ref_json,
            revision, created_at, updated_at"""


class MissingDocument(Exception):
    pass


class DraftConflict(Exception):
    pass


def _json(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False)


def _wire_money(profile):
    for group in ("cash_items_json", "assets_json", "debts_json"):
        if group in profile:
            for row in profile[group]:
                for field in ("amount", "received_amount", "finance_cost", "balance", "monthly_installment"):
                    if field in row:
                        row[field] = str(row[field])
    return profile


def _without_links(value):
    if isinstance(value, str):
        return strip_link_destinations(value)
    if isinstance(value, list):
        return [_without_links(entry) for entry in value]
    if isinstance(value, dict):
        return {key: _without_links(entry) for key, entry in value.items()}
    return value


def normalize_payload(payload):
    fields(payload, set(), {"profile", "transactions", "worksheet"})
    profile = payload.get("profile", {})
    fields(profile, set(), _AMOUNTS | _DETAILS)
    result = {key: str(money(value)) for key, value in profile.items() if key in _AMOUNTS}
    structured = _details({key: value for key, value in profile.items() if key in _DETAILS},
                          "toman", 0, {"memar_emergency_months_default": 6})
    result.update(_wire_money({key: structured[key] for key in _DETAILS & profile.keys()}))
    rows = payload.get("transactions", [])
    if not isinstance(rows, list) or len(rows) > 250:
        raise ValueError("فهرست تراکنش‌ها معتبر نیست.")
    transactions = []
    for row in rows:
        fields(row, {"type", "amount"}, {"date", "description", "category"})
        if row["type"] not in ("income", "expense"):
            raise ValueError("نوع تراکنش معتبر نیست.")
        line = {"type": row["type"], "amount": str(money(row["amount"]))}
        for key, limit in (("date", 40), ("description", 250), ("category", 100)):
            value = row.get(key, "")
            if not isinstance(value, str) or len(value) > limit or "\x00" in value or any(
                "\ud800" <= char <= "\udfff" for char in value
            ):
                raise ValueError("متن تراکنش معتبر نیست.")
            line[key] = value
        transactions.append(line)
    entry = {"profile": result, "transactions": transactions}
    if "worksheet" in payload:
        fields(payload["worksheet"], {"worksheet_type", "title", "payload_json"}, {"status"})
        entry["worksheet"] = payload["worksheet"]
    return _without_links(entry)


def _upload_options(conn):
    value = conn.execute("SELECT coach_l1.upload_settings() AS options").fetchone()["options"]
    cap = value.get("upload_max_size_mb", 10)
    return (cap if type(cap) is int and 1 <= cap <= 10 else 10) * 1024 * 1024, value.get("vision_extraction_enabled") is True


def _worksheet_seed(profile):
    if profile.get("assets_json"):
        keys = ("title", "is_insured", "risk_insurance_plan")
        items = [{key: asset[key] for key in keys} for asset in profile["assets_json"]]
        for item in items:
            item["title"] = item["title"][:125]
        return {"worksheet_type": "risk_insurance_checklist", "title": "پوشش ریسک دارایی‌های واردشده",
                "payload_json": {"assets": items}}
    return {"worksheet_type": "purchase_filter", "title": "فیلتر خرید واردشده",
            "payload_json": {"amount": profile.get("monthly_expenses", "0"), "really_need": False,
                             "need_now": False, "has_alternative": False, "opportunity_note": ""}}


def stage_upload(conn, owner, filename, data, target, cleanup):
    if target not in TARGETS:
        raise ValueError("هدف ثبت سند معتبر نیست.")
    limit, vision = _upload_options(conn)
    ext, kind, mime, stored = storage.validate_file(filename, data, limit)
    if kind in ("csv", "excel"):
        payload, warnings = extract_tabular(stored, kind)
        payload = normalize_payload(payload)
        method, confidence = "deterministic_" + kind, {"source": "tabular"}
    else:
        method, payload, warnings, confidence = extract_media(stored, mime, allowed=vision, normalize=normalize_payload)
        if method == "vision_llm" and payload["transactions"]:
            payload["profile"] = {**_totals(payload["transactions"]), **payload["profile"]}
    if target == "worksheet" and "worksheet" not in payload:
        payload["worksheet"] = _worksheet_seed(payload["profile"])
        warnings.append("عنوان و معیارهای کاربرگ پیشنهادی را پیش از ثبت مرور کنید.")
    if len(_json(payload).encode()) > 300_000:
        raise ValueError("پیش‌نمایش سند بیش از حد بزرگ است.")
    if target == "financial_snapshot" and not set(_BASE[:3]) <= payload["profile"].keys():
        warnings.append("مقادیر ماهانهٔ خالی را بررسی کنید. در ثبت نخست مقادیر واردنشده صفر می‌مانند.")
    ident = uuid4()
    relative = storage.store(owner, ident, ext, stored)
    cleanup.append(lambda committed: None if committed else storage.remove(owner, relative))
    document = conn.execute(
        f"""INSERT INTO coach_l1.uploaded_documents
            (id,user_id,original_filename,source_kind,mime_type,size_bytes,sha256_hex,storage_rel_path,
             exif_stripped,extraction_method,status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'staged') RETURNING {_DOC}""",
        (ident, owner, filename, kind, mime, len(stored), sha256(stored).hexdigest(),
         relative, kind == "image", method),
    ).fetchone()
    draft = conn.execute(
        f"""INSERT INTO coach_l1.extraction_drafts
            (document_id,user_id,target_type,extracted_payload_json,warnings_json,confidence_meta_json)
            VALUES (%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb) RETURNING {_DRAFT}""",
        (ident, owner, target, _json(payload), _json(warnings), _json(confidence)),
    ).fetchone()
    return {"document": document, "draft": draft}


def _document(conn, owner, ident, *, lock=False):
    row = conn.execute(
        f"""SELECT {_DOC}{', storage_rel_path' if lock else ''} FROM coach_l1.uploaded_documents
            WHERE user_id=%s AND id=%s""" + (" FOR UPDATE" if lock else ""), (owner, UUID(ident)),
    ).fetchone()
    if row is None:
        raise MissingDocument()
    return row


def list_documents(conn, owner):
    return conn.execute(
        f"""SELECT {_DOC} FROM coach_l1.uploaded_documents
            WHERE user_id=%s ORDER BY created_at DESC,id""", (owner,),
    ).fetchall()


def document_detail(conn, owner, ident):
    document = _document(conn, owner, ident)
    draft = conn.execute(
        f"SELECT {_DRAFT} FROM coach_l1.extraction_drafts WHERE user_id=%s AND document_id=%s",
        (owner, document["id"]),
    ).fetchone()
    return {"document": document, "draft": draft}


def delete_document(conn, owner, ident, cleanup):
    row = _document(conn, owner, ident, lock=True)
    cleanup.append(storage.quarantine(owner, row["storage_rel_path"]))
    conn.execute("DELETE FROM coach_l1.uploaded_documents WHERE id=%s AND user_id=%s", (row["id"], owner))


def _locked_draft(conn, owner, ident):
    # Every edit, delete and confirmation acquires the document lock first.
    draft_id = UUID(ident)
    pointer = conn.execute(
        "SELECT document_id FROM coach_l1.extraction_drafts WHERE id=%s AND user_id=%s", (draft_id, owner),
    ).fetchone()
    if pointer is None:
        raise MissingDocument()
    _document(conn, owner, str(pointer["document_id"]), lock=True)
    row = conn.execute(
        f"SELECT {_DRAFT} FROM coach_l1.extraction_drafts WHERE id=%s AND user_id=%s FOR UPDATE",
        (draft_id, owner),
    ).fetchone()
    if row is None:
        raise MissingDocument()
    return row


def _revision(row, payload):
    if "revision" in payload and (type(payload["revision"]) is not int or payload["revision"] != row["revision"]):
        raise DraftConflict()


def _totals(rows):
    names = ("date", "description", "amount", "type", "category")
    table = [list(names), *[[row[key] for key in names] for row in rows]]
    return extract_sheets([("", table)], use_book=False)[0]["profile"]


def edit_draft(conn, owner, ident, body):
    fields(body, {"payload"}, {"target_type", "revision"})
    row = _locked_draft(conn, owner, ident)
    if row["status"] != "staged":
        raise DraftConflict()
    _revision(row, body)
    target = body.get("target_type", row["target_type"])
    if target not in TARGETS:
        raise ValueError("هدف ثبت سند معتبر نیست.")
    value = normalize_payload(body["payload"])
    before = row["edited_payload_json"] or row["extracted_payload_json"]
    if before["transactions"] != value["transactions"] and len(before["transactions"]) < 250:
        old_totals, new_totals = _totals(before["transactions"]), _totals(value["transactions"])
        for key in old_totals.keys() | new_totals.keys():
            if before["profile"].get(key) == value["profile"].get(key) and (
                key not in before["profile"] or before["profile"][key] == old_totals.get(key)
            ):
                value["profile"][key] = new_totals.get(key, "0")
    return conn.execute(
        f"""UPDATE coach_l1.extraction_drafts SET edited_payload_json=%s::jsonb,target_type=%s,
            revision=revision+1,updated_at=clock_timestamp() WHERE id=%s AND user_id=%s RETURNING {_DRAFT}""",
        (_json(value), target, row["id"], owner),
    ).fetchone()


def _apply_profile(conn, owner, values):
    if not values:
        raise ValueError("دست‌کم یک مقدار مالی را وارد کنید.")
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,25))", (owner,))
    existing = memar_summary(conn, owner)["profile"]
    base = existing or {key: "0" for key in _BASE}
    payload = {**base, **values, "currency_input_unit": "toman"}
    if "emergency_fund_balance" in values:
        payload["emergency_fund"] = values["emergency_fund_balance"]
    elif "emergency_fund" in values:
        payload["emergency_fund_balance"] = values["emergency_fund"]
    snapshot = save_snapshot(conn, owner, payload)
    return {"snapshot_id": snapshot["id"]}


def finalize_draft(conn, owner, ident, body, *, confirm):
    fields(body, set(), {"revision"})
    row = _locked_draft(conn, owner, ident)
    target_status = "confirmed" if confirm else "discarded"
    if row["status"] == target_status:
        return row
    if row["status"] != "staged":
        raise DraftConflict()
    _revision(row, body)
    target = row["target_type"]
    data = normalize_payload(row["edited_payload_json"] or row["extracted_payload_json"]) if confirm else None
    ref = {} if confirm else None
    if confirm and target == "financial_snapshot":
        ref = _apply_profile(conn, owner, data["profile"])
    elif confirm and target == "worksheet":
        if "worksheet" not in data:
            raise ValueError("عنوان، نوع و اطلاعات کاربرگ را وارد کنید.")
        ref = {"worksheet_id": str(save_worksheet(conn, owner, data["worksheet"])["id"])}
    elif confirm and target == "chat_context":
        if not data["profile"] or not any(key in data["profile"] for key in _AMOUNTS):
            raise ValueError("برای زمینهٔ گفت‌وگو یک مقدار مالی وارد کنید.")
        ref = {"confirmed_draft_id": str(row["id"])}
    result = conn.execute(
        f"""UPDATE coach_l1.extraction_drafts SET status=%s,confirmed_at=CASE WHEN %s THEN clock_timestamp() END,
             edited_payload_json=CASE WHEN %s THEN %s::jsonb ELSE edited_payload_json END,
             committed_ref_json=%s::jsonb,revision=revision+1,updated_at=clock_timestamp()
             WHERE id=%s AND user_id=%s RETURNING {_DRAFT}""",
        (target_status, confirm, confirm, _json(data) if confirm else None,
         _json(ref) if confirm else None, row["id"], owner),
    ).fetchone()
    if confirm and target == "specialist_review":
        case = conn.execute("SELECT coach_l1.confirm_document_review(%s) AS case_code", (row["id"],)).fetchone()
        if not case["case_code"]:
            raise DraftConflict()
        result = conn.execute(
            f"""UPDATE coach_l1.extraction_drafts SET committed_ref_json=%s::jsonb
                WHERE id=%s AND user_id=%s RETURNING {_DRAFT}""",
            (_json(case), row["id"], owner),
        ).fetchone()
    conn.execute(
        "UPDATE coach_l1.uploaded_documents SET status=%s,updated_at=clock_timestamp() WHERE id=%s AND user_id=%s",
        (target_status, row["document_id"], owner),
    )
    return result


def confirmed_chat_summary(conn, owner):
    row = conn.execute(
        """SELECT COALESCE(edited_payload_json,extracted_payload_json)->'profile' AS profile
           FROM coach_l1.extraction_drafts WHERE user_id=%s AND target_type='chat_context' AND status='confirmed'
           ORDER BY confirmed_at DESC,id LIMIT 1""", (owner,),
    ).fetchone()
    if not row:
        return ""
    profile = row["profile"]
    labels = {"monthly_income": "درآمد ماهانه", "monthly_expenses": "هزینهٔ ماهانه",
              "monthly_installments": "اقساط ماهانه", "monthly_housing_rent": "اجاره",
              "emergency_fund_balance": "صندوق اضطراری", "savings_fund_balance": "صندوق پس‌انداز",
              "giving_fund_balance": "صندوق یاری"}
    facts = [f"{label} {profile[key]} تومان" for key, label in labels.items()
             if key in profile and isinstance(profile[key], str) and profile[key].isascii() and profile[key].isdecimal()]
    return ("سند تأییدشدهٔ کاربر: " + "، ".join(facts)) if facts else ""
