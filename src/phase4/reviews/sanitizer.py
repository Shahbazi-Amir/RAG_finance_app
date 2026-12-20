"""Restrict contact data and strip contact-like text from review responses."""

import re
import unicodedata


_EMAIL = re.compile(r"[\w.+%-]+@[\w.-]+\.[^\W\d_]{2,}", re.UNICODE)
_NUMBER = re.compile(r"(?<!\d)(?:\+\s*)?\d(?:[\s().\-]*\d){8,}")
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_REDACTED = "[حذف‌شده]"


def scrub_text(text):
    text = unicodedata.normalize("NFKC", text)
    text = "".join(char for char in text if unicodedata.category(char) != "Cf" or char == "\u200c")
    return _NUMBER.sub(_REDACTED, _EMAIL.sub(_REDACTED, text))


def contact_identity(value):
    """Only these contact fields can cross the consent boundary."""
    if not isinstance(value, dict) or not value or value.keys() - {"name", "email", "phone"}:
        raise ValueError("اطلاعات تماس معتبر نیست.")
    contact = {}
    for key, text in value.items():
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 160 or any(not char.isprintable() and char != "\u200c" for char in text):
            raise ValueError("مقدار اطلاعات تماس معتبر نیست.")
        text = text.strip()
        if (key == "email" and not _EMAIL.fullmatch(text)
                or key == "phone" and not _NUMBER.fullmatch(text.translate(_DIGITS))
                or key == "name" and not re.fullmatch(r"[^\W\d_]+(?:[ '\u200c’-][^\W\d_]+)*", text)):
            raise ValueError("نام، ایمیل یا شمارهٔ تماس معتبر نیست.")
        contact[key] = text
    return contact


def project_review(row):
    """Project the wire contract independently of the SQL caller."""
    card = {key: row[key] for key in (
        "case_code", "source_type", "trigger_reason", "priority", "status",
        "identity_consent_granted", "created_at", "updated_at", "reviewed_at",
        "claimed_by_me", "can_decide", "verified_by_specialist",
    ) if key in row}
    for key in ("final_specialist_response", "clarification"):
        if key in row:
            card[key] = scrub_text(row[key]) if isinstance(row[key], str) else None
    if "anonymized_payload_json" in row:
        card["anonymized_payload_json"] = safe_evidence(row["anonymized_payload_json"])
        draft = row["ai_draft_analysis"]
        card["ai_draft_analysis"] = {"summary": scrub_text(draft["summary"]),
                                     "evidence": card["anonymized_payload_json"],
                                     "next_step": scrub_text(draft["next_step"])}
        card["notes"] = [
            {"visibility": item["visibility"], "body": scrub_text(item["body"]),
             "author_role": item["author_role"], "created_at": item["created_at"]}
            for item in row["notes"]
        ]
    if row.get("identity_consent_granted") is True and row.get("contact_identity"):
        card["contact_identity"] = contact_identity(row["contact_identity"])
    return card


def safe_evidence(data):
    numeric = {"monthly_income_toman", "monthly_expenses_toman", "monthly_installments_toman",
               "emergency_fund_toman", "debt_to_income", "score", "amount", "item_count", "completed_steps", "uninsured_count"}
    selected = {key: data[key] for key in numeric & data.keys() if type(data[key]) in (int, float)}
    for key, allowed in (
        ("worksheet_type", ("purchase_filter", "investment_charter", "risk_insurance_checklist", "money_beliefs")),
        ("worksheet_status", ("draft", "active", "completed")),
        ("recommendation", ("decline", "defer", "consider_alternative", "buy")),
    ):
        if data.get(key) in allowed:
            selected[key] = data[key]
    if data.get("renderer_type") in {"radar_24", "radar_6", "ladder_5", "allocation_band", "standard_likert"}:
        selected["renderer_type"] = data["renderer_type"]
    if data.get("document_import") is True:
        selected["document_import"] = True
    if type(data.get("narrative_present")) is bool:
        selected["narrative_present"] = data["narrative_present"]
    if "answers" in data:
        selected["answers"] = [
            {"question": row["question"], "value": row["value"]}
            for row in data["answers"]
            if type(row.get("question")) is int and isinstance(row.get("value"), str)
            and re.fullmatch(r"[0-9]{1,3}|[abc]|low|mid|high", row["value"])
        ]
    return selected


def safe_qualitative_profile(data):
    """Project only structured memory fields, never contact or raw provenance."""
    if not isinstance(data, dict):
        return {}
    result = {}
    for key in ('occupation', 'income_stability', 'family_status', 'housing_status', 'primary_concern'):
        if isinstance(data.get(key), str):
            result[key] = scrub_text(data[key])
    if type(data.get('dependents_count')) is int:
        result['dependents_count'] = data['dependents_count']
    if isinstance(data.get('goals_json'), list):
        result['goals_json'] = [
            {'title': scrub_text(goal['title']),
             'target_amount_toman': goal.get('target_amount_toman') if type(goal.get('target_amount_toman')) is int else None,
             'horizon': goal.get('horizon') if goal.get('horizon') in ('short', 'medium', 'long') else None}
            for goal in data['goals_json'] if isinstance(goal, dict) and isinstance(goal.get('title'), str)
        ]
    if isinstance(data.get('constraints_json'), list):
        result['constraints_json'] = [scrub_text(value) for value in data['constraints_json'] if isinstance(value, str)]
    return result
