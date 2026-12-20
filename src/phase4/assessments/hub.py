"""Grouped catalog and shared chat/assessment attempt workflow."""

import json

from src.phase4.domain.pack_validator import CODE
from .packs import PackConflict, PackForbidden, PackNotFound, published_packs, pack_detail
from .service import AssessmentConflict, save_draft, submit_assessment


def validate_grouping(payload):
    fields = {"pack_code", "category", "level", "estimated_minutes", "priority", "chat_key"}
    if not isinstance(payload, dict) or set(payload) != fields:
        raise ValueError("اطلاعات دسته‌بندی معتبر نیست.")
    for key in ("pack_code", "chat_key"):
        if not isinstance(payload[key], str) or not CODE.fullmatch(payload[key]):
            raise ValueError("شناسهٔ بسته معتبر نیست.")
    if not isinstance(payload["category"], str) or not 1 <= len(payload["category"].strip()) <= 100:
        raise ValueError("دسته معتبر نیست.")
    for key, maximum in (("level", 5), ("estimated_minutes", 180), ("priority", 1000)):
        if type(payload[key]) is not int or not 1 <= payload[key] <= maximum:
            raise ValueError("مقدار دسته‌بندی معتبر نیست.")


def grouping(conn, payload=None):
    if payload is not None:
        validate_grouping(payload)
    data = conn.execute("SELECT coach_l1.assessment_grouping(%s::jsonb) AS result",
                        (json.dumps(payload, ensure_ascii=False) if payload is not None else None,)).fetchone()["result"]
    if data is None:
        raise PackNotFound()
    if isinstance(data, dict) and data.get("error") == "forbidden":
        raise PackForbidden()
    if isinstance(data, dict) and data.get("error") == "conflict":
        raise PackConflict("کلید اتصال به چت تکراری است.")
    return data


def catalog(conn, owner, filters):
    if not isinstance(filters, dict) or not filters.keys() <= {"category", "status", "limit", "offset"}:
        raise ValueError("فیلتر معتبر نیست.")
    limit, offset = int(filters.get("limit", 20)), int(filters.get("offset", 0))
    status = filters.get("status")
    if not 1 <= limit <= 100 or not 0 <= offset <= 100000 or status not in (None, "draft", "submitted", "not_started"):
        raise ValueError("صفحه یا وضعیت معتبر نیست.")
    metadata = {item["pack_code"]: item for item in grouping(conn)}
    items = []
    for pack in published_packs(conn, owner):
        code = pack["pack_code"]
        info = metadata.get(code, {"pack_code": code, "category": "عمومی", "level": 1,
                                  "estimated_minutes": max(1, pack["question_count"]),
                                  "priority": 100 if pack["is_primary"] else 200, "chat_key": code})
        items.append({**pack, **info, "completion_status": pack["completion_status"] or "not_started"})
    order = {"draft": 0, "not_started": 1, "submitted": 2}
    items.sort(key=lambda item: (order[item["completion_status"]], item["priority"], item["level"], item["pack_code"]))
    recommendation = next((item["pack_code"] for item in items if item["completion_status"] != "submitted"), None)
    categories = sorted({item["category"] for item in items})
    items = [item for item in items if (not filters.get("category") or item["category"] == filters["category"])
             and (not status or item["completion_status"] == status)]
    return {"items": items[offset:offset+limit], "categories": categories, "recommended_pack": recommendation,
            "limit": limit, "offset": offset, "total": len(items)}


def chat_assessment(conn, owner, payload):
    if not isinstance(payload, dict) or len({"pack_code", "chat_key"} & payload.keys()) != 1:
        raise ValueError("بستهٔ آزمون معتبر نیست.")
    selector = "pack_code" if "pack_code" in payload else "chat_key"
    value = payload[selector]
    if not isinstance(value, str) or not CODE.fullmatch(value):
        raise ValueError("بستهٔ آزمون معتبر نیست.")
    code = value
    if selector == "chat_key":
        matches = [item["pack_code"] for item in grouping(conn) if item["chat_key"] == value]
        code = matches[0] if matches else value
    operation = payload.get("operation")
    allowed = {selector, "operation"}
    if operation == "answer":
        allowed |= {"version_code", "revision", "question_id", "answer"}
    if operation not in ("start", "link", "answer") or set(payload) != allowed:
        raise ValueError("درخواست آزمون معتبر نیست.")
    detail = pack_detail(conn, owner, code)
    if detail is None:
        raise PackNotFound()
    definition = detail["assessment"]
    link = "/v1/assessments/packs/" + code
    if operation == "link":
        return {"pack_code": code, "assessment_url": link, "assessment": definition}
    state = detail["draft"] or detail["attempt"]
    if state is None or (state["status"] == "submitted" and state["version_code"] != definition["version_code"]):
        if operation != "start":
            raise AssessmentConflict()
        state = save_draft(conn, owner, {"pack_code": code, "version_code": definition["version_code"],
                                        "revision": 0, "answers": {}})
    questions = state.get("questions_json", definition["questions_json"])
    renderer = state.get("renderer_type", definition["renderer_type"])
    version = state["version_code"]
    answers = state["answers_json"]

    if operation == "answer":
        if (state["status"] != "draft" or payload["version_code"] != version
                or type(payload["revision"]) is not int or payload["revision"] != state["revision"]):
            raise AssessmentConflict()
        next_question = next((q for q in questions if q["id"] not in answers), None)
        if next_question is None or payload["question_id"] != next_question["id"]:
            raise AssessmentConflict()
        state = save_draft(conn, owner, {"pack_code": code, "version_code": version, "revision": state["revision"],
                                        "answers": {**answers, next_question["id"]: payload["answer"]}})
        answers = state["answers_json"]
    next_question = next((q for q in questions if q["id"] not in answers), None)
    if state["status"] == "draft" and next_question is None:
        state = submit_assessment(conn, owner, {"pack_code": code, "version_code": version, "revision": state["revision"]})
    if state["status"] == "submitted":
        next_question = None
    elif next_question and renderer == "radar_6":
        next_question = {**next_question, "choices": {str(n): str(n) for n in range(101)}}
    return {"pack_code": code, "assessment_url": link, "version_code": version,
            "status": state["status"], "revision": state["revision"], "next_question": next_question,
            "result": state["computed_result_json"]}
