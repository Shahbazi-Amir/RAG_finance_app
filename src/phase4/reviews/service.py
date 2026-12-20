"""Authenticated review queue operations and allowed payloads."""

import json
import re

from src.phase4.reviews.sanitizer import contact_identity, project_review, scrub_text, safe_qualitative_profile


CASE = re.compile(r"CASE-[A-F0-9]{32}")
STATUSES = ("pending", "in_review", "approved", "needs_clarification", "closed")
PRIORITIES = ("normal", "high", "urgent")


class ReviewError(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code


def _fields(payload, allowed):
    if not isinstance(payload, dict) or payload.keys() - allowed:
        raise ValueError("فیلدهای درخواست معتبر نیستند.")


def _consent(payload, *, required):
    if (required or "granted" in payload) and type(payload.get("granted")) is not bool:
        raise ValueError("رضایت باید صریح باشد.")
    if "contact_identity" in payload:
        if payload.get("granted") is not True:
            raise ValueError("اطلاعات تماس فقط با رضایت صریح پذیرفته می‌شود.")
        payload = {**payload, "contact_identity": contact_identity(payload["contact_identity"])}
    return payload


def user_review(conn, operation, code, payload):
    if operation == "request":
        _fields(payload, {"source_type", "source_id", "granted", "contact_identity"})
        kind = payload.get("source_type", "manual_request")
        if kind not in ("assessment", "profile_risk", "worksheet", "manual_request"):
            raise ValueError("منبع ارجاع معتبر نیست.")
        ident = payload.get("source_id")
        if "source_id" in payload and (
            kind == "manual_request" or not isinstance(ident, str) or
            not re.fullmatch(r"[1-9][0-9]{0,18}" if kind == "profile_risk" else r"[A-Za-z0-9._-]{1,64}", ident)
        ):
            raise ValueError("شناسهٔ منبع معتبر نیست.")
        payload = _consent({**payload, "source_type": kind}, required=False)
    elif operation == "consent":
        _fields(payload, {"granted", "contact_identity"})
        payload = _consent(payload, required=True)
    return _call(conn, "user", operation, code, payload)


def specialist_review(conn, operation, code, payload):
    if operation == "list":
        _fields(payload, {"status", "priority"})
        if ("status" in payload and payload["status"] not in STATUSES
                or "priority" in payload and payload["priority"] not in PRIORITIES):
            raise ValueError("وضعیت یا اولویت معتبر نیست.")
    elif operation == "decision":
        _fields(payload, {"decision", "response", "internal_note"})
        response, note = payload.get("response"), payload.get("internal_note", "")
        if (payload.get("decision") not in ("approved", "needs_clarification")
                or not isinstance(response, str) or not 1 <= len(response.strip()) <= 2000
                or not isinstance(note, str) or len(note) > 2000 or "\x00" in response + note):
            raise ValueError("پاسخ یا یادداشت بررسی معتبر نیست.")
        payload = {**payload, "response": scrub_text(response.strip()), "internal_note": scrub_text(note.strip())}
    else:
        _fields(payload, set())
    return _call(conn, "specialist", operation, code, payload)


def _call(conn, scope, operation, code, payload):
    if code is not None and not CASE.fullmatch(code):
        raise ReviewError(404, "REVIEW_NOT_FOUND")
    fn = "coach_l1.review_user" if scope == "user" else "coach_l1.review_specialist"
    result = conn.execute(f"SELECT {fn}(%s,%s,%s::jsonb) AS result",
                          (operation, code, json.dumps(payload, ensure_ascii=False))).fetchone()["result"]
    if result is None:
        raise ReviewError(404, "REVIEW_NOT_FOUND")
    if operation == "list" and isinstance(result, list):
        return {"items": [project_review(row) for row in result]}
    if "error" in result:
        error = result["error"]
        if error == "forbidden":
            raise ReviewError(403, "REVIEW_FORBIDDEN")
        if error == "conflict":
            raise ReviewError(409, "REVIEW_CONFLICT")
        raise ReviewError(422, "INVALID_REVIEW")
    return project_review(result)


def _consultation_result(conn, function, params):
    row = conn.execute(function, params).fetchone()
    result = row["result"]
    if result is None:
        raise ReviewError(404, "REVIEW_NOT_FOUND")
    if "error" in result:
        error = result["error"]
        if error == "profile_incomplete":
            return result
        raise ReviewError({"forbidden": 403, "conflict": 409}.get(error, 422), error.upper())
    return result


def consultation_request(conn, payload):
    from uuid import UUID

    _fields(payload, {"key", "question", "concern"})
    if set(payload) != {"key", "question", "concern"} or not isinstance(payload["key"], str):
        raise ValueError("درخواست مشاوره معتبر نیست.")
    data = {"key": str(UUID(payload["key"]))}
    for key, maximum in (("question", 2000), ("concern", 500)):
        value = payload[key]
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum or "\x00" in value:
            raise ValueError("متن درخواست معتبر نیست.")
        data[key] = scrub_text(value.strip())
    return _consultation_result(conn, "SELECT coach_l1.consultation_request(%s::jsonb) AS result",
                                (json.dumps(data, ensure_ascii=False),))


def consultation_case(conn, operation, code, payload=None):
    if not CASE.fullmatch(code):
        raise ReviewError(404, "REVIEW_NOT_FOUND")
    result = _consultation_result(conn, "SELECT coach_l1.consultation_case(%s,%s,%s::jsonb) AS result",
                                  (operation, code, json.dumps(payload or {})))
    if operation == "package" and "qualitative_profile" in result["package"]:
        result["package"]["qualitative_profile"] = safe_qualitative_profile(result["package"]["qualitative_profile"])
    return result
