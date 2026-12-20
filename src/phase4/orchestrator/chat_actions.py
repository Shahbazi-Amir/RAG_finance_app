"""Owner-scoped chat projections and confirmed commands over the domain services."""

from datetime import datetime
from hashlib import sha256
import json
import re
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictBool, TypeAdapter

from src.phase4.actions.service import list_actions, set_completed
from src.phase4.assessments.context import latest_base_assessment
from src.phase4.assessments.courses import course_catalog, record_course
from src.phase4.assessments.packs import pack_detail, published_packs
from src.phase4.assessments.personalization import preferences
from src.phase4.assessments.service import AssessmentConflict, save_draft, submit_assessment
from src.phase4.billing.service import state as billing_state
from src.phase4.calculators.chat_profile import _normalized_command, profile_payload, proposed_amounts
from src.phase4.calculators.health import monthly_surplus
from src.phase4.coaching.checkin import build_coaching_brief, record_checkin
from src.phase4.coaching.roadmap import promote_item_to_action, set_item_status
from src.phase4.domain.ladder import assess_ladder
from src.phase4.ingestion import ledger
from src.phase4.profile.memory import get_memory
from src.phase4.profile.service import latest_snapshot, memar_summary, save_snapshot
from src.phase4.reviews.service import consultation_request


class ChatCommandError(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToggleTask(StrictModel):
    action_task_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    is_completed: StrictBool


class RoadmapTarget(StrictModel):
    item_id: UUID


class RoadmapStatus(RoadmapTarget):
    status: Literal["active", "completed", "dismissed"]


class AssessmentStep(StrictModel):
    pack_code: str
    version_code: str
    revision: int = Field(ge=0)
    question_id: str
    choice_id: str


class ConsultationRequest(StrictModel):
    question: str = Field(min_length=1, max_length=2000)
    concern: str = Field(min_length=1, max_length=500)


class LessonStep(StrictModel):
    course: str
    lesson: str


class FinancialProposal(StrictModel):
    snapshot_id: int | None
    amounts: dict[Literal["monthly_income", "monthly_expenses", "monthly_installments", "emergency_fund"],
                  Annotated[int, Field(ge=0)]] = Field(min_length=1)


class LedgerProposal(StrictModel):
    direction: Literal["income", "expense"]
    amount_toman: int
    occurred_at: str
    category: str
    description: str
    account: str | None


class ActionOffer(StrictModel):
    action_id: str = Field(pattern=r"^offer-[a-f0-9]{64}$")
    label_fa: str
    idempotency_key: str = Field(pattern=r"^cg3-[a-f0-9]{64}$")
    requires_confirmation: StrictBool
    confirmed: StrictBool = False


class ToggleOffer(ActionOffer):
    action_type: Literal["toggle_action_task"]
    payload: ToggleTask


class PromoteOffer(ActionOffer):
    action_type: Literal["promote_roadmap_item"]
    payload: RoadmapTarget


class StatusOffer(ActionOffer):
    action_type: Literal["update_roadmap_item_status"]
    payload: RoadmapStatus


class CheckinOffer(ActionOffer):
    action_type: Literal["record_checkin"]
    payload: StrictModel


class AssessmentOffer(ActionOffer):
    action_type: Literal["answer_assessment_step"]
    payload: AssessmentStep


class ConsultationOffer(ActionOffer):
    action_type: Literal["submit_consultation_request"]
    payload: ConsultationRequest


class LessonOffer(ActionOffer):
    action_type: Literal["complete_lesson_step"]
    payload: LessonStep


class ProposalOffer(ActionOffer):
    action_type: Literal["confirm_financial_proposal"]
    payload: FinancialProposal | LedgerProposal


ChatAction = Annotated[
    ToggleOffer | PromoteOffer | StatusOffer | CheckinOffer | AssessmentOffer | ConsultationOffer | LessonOffer | ProposalOffer,
    Field(discriminator="action_type"),
]
ACTION_ADAPTER = TypeAdapter(ChatAction)


def json_value(value):
    """Match the REST wire representation before persisting a receipt."""
    def encode(item):
        if isinstance(item, UUID):
            return str(item)
        if isinstance(item, datetime):
            return item.isoformat()
        raise TypeError(type(item).__name__)
    return json.loads(json.dumps(value, default=encode, ensure_ascii=False))


def _digest(value):
    return sha256(json.dumps(json_value(value), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def offer(conn, owner, scope, kind, label, payload, *, confirmation=False):
    digest = _digest([owner, scope, kind, payload])
    action = ACTION_ADAPTER.validate_python({
        "action_id": "offer-" + digest, "idempotency_key": "cg3-" + digest, "action_type": kind,
        "label_fa": label, "payload": payload, "requires_confirmation": confirmation,
    }).model_dump(mode="json", exclude={"confirmed"})
    conn.execute(
        """INSERT INTO coach_l1.coach_turn_receipts (owner_id,idempotency_key,request_digest,question,result)
           VALUES (%s,%s,%s,%s,%s) ON CONFLICT (owner_id,idempotency_key) DO NOTHING""",
        (owner, action["action_id"], digest, label, Jsonb(action)),
    )
    return action


def _assessment_step(conn, owner, pack_code=None):
    if pack_code is None:
        packs = published_packs(conn, owner)
        preferred = next((pack for pack in packs if pack["completion_status"] == "draft"), None)
        preferred = preferred or next((pack for pack in packs if pack["pack_code"] == "quick_15"
                                       and pack["completion_status"] != "submitted"), None)
        preferred = preferred or next((pack for pack in packs if pack["completion_status"] != "submitted"), None)
        pack_code = (preferred or (packs[0] if packs else {})).get("pack_code")
    if not pack_code:
        return None, None
    detail = pack_detail(conn, owner, pack_code)
    if detail is None:
        return None, None
    draft = detail["draft"]
    assessment = draft or detail["assessment"]
    answers = draft["answers_json"] if draft else {}
    questions = assessment["questions_json"]
    submitted = not draft and assessment.get("submitted_result") is not None
    question = None if submitted else next((item for item in questions if item["id"] not in answers), None)
    if question is None and draft and questions:
        question = questions[-1]
    choices = {}
    if question:
        choices = ({str(value): str(value) for value in range(101)}
                   if assessment["renderer_type"] == "radar_6" else question["choices"])
    return {
        "pack_code": pack_code, "version_code": assessment["version_code"], "title": assessment["title"],
        "revision": draft["revision"] if draft else 0, "answered": len(answers),
        "total": len(questions), "submitted": submitted,
        "question_id": question["id"] if question else None,
        "question_text": question["text"] if question else None,
        "choices": [{"id": key, "label": label} for key, label in choices.items()],
    }, draft


def consultation_preview(conn, owner, snapshot, profile_enabled):
    fields = ("monthly_income_toman", "monthly_expenses_toman", "monthly_installments_toman", "emergency_fund_toman")
    memory = get_memory(conn, owner) if profile_enabled else {}
    return {
        "ready": snapshot is not None,
        "missing_fields": [] if snapshot else list(fields),
        "financial_status": {field: snapshot[field] for field in fields} if snapshot and profile_enabled else None,
        "has_base_assessment": bool(latest_base_assessment(conn, owner)) if profile_enabled else None,
        "primary_concern": memory.get("primary_concern"),
    }


def render_views(conn, owner, scope, views, *, question="", advisory=False, force=False):
    """Load live data in the authenticated transaction, then issue exact command offers."""
    fields = {"ui_cards": [], "chat_actions": [], "positioning_question": None}
    if not views and not advisory:
        return fields
    enabled = preferences(conn, owner)["profile_enabled"]
    if not enabled and not force:
        return fields
    views = list(views)
    brief = (build_coaching_brief(conn, owner, include_owner_cards=True, respect_preference=not force)
             if advisory or set(views) & {"coaching_roadmap", "checkin_progress", "learning_recommendation"}
             else None)
    if brief:
        fields["positioning_question"] = brief["next_positioning_question"] if enabled else None
        checkin = brief["checkin"]
        roadmap = brief["roadmap"]
        if advisory and not views and checkin["next_best_action"]:
            views.append("coaching_roadmap")
    if not brief and enabled:
        from src.phase4.coaching.positioning import positioning
        from src.phase4.coaching.roadmap import load_evidence
        fields["positioning_question"] = positioning(
            conn, owner, load_evidence(conn, owner))["next_positioning_question"]

    snapshot = latest_snapshot(conn, owner) if set(views) & {
        "financial_health_summary", "competency_ladder", "consultation_package_preview",
    } else None

    def add(kind, label, payload, confirmation=False):
        fields["chat_actions"].append(offer(conn, owner, scope, kind, label, payload, confirmation=confirmation))

    for view in dict.fromkeys(views):
        if view == "financial_health_summary":
            metrics = snapshot["computed_metrics"] if snapshot else {}
            data = {
                "monthly_cashflow_toman": monthly_surplus(snapshot["monthly_income_toman"],
                    snapshot["monthly_expenses_toman"], snapshot["monthly_installments_toman"]) if snapshot else None,
                "health_score": metrics.get("score"), "debt_ratio": metrics.get("dti"),
                "emergency_months": metrics.get("emergency_coverage_months"),
                "three_funds": memar_summary(conn, owner)["summary"]["three_funds"] if snapshot else None,
            }
        elif view == "competency_ladder":
            assessment = latest_base_assessment(conn, owner)
            position = assess_ladder(snapshot, assessment["computed_result_json"] if assessment else None)
            data = {"current": position.current_title, "next": position.next_title, "focus": position.focus}
        elif view == "coaching_roadmap":
            data = {"roadmap": roadmap, "next_best_action": checkin["next_best_action"]}
            items = [item for bucket in roadmap.values() for item in bucket]
            if advisory and not force:
                suggested = checkin["next_best_action"]
                items = [item for item in items if suggested and str(item["id"]) == suggested["roadmap_item_id"]]
                item_ids = {item["id"] for item in items}
                data["roadmap"] = {bucket: [item for item in entries if item["id"] in item_ids]
                                   for bucket, entries in roadmap.items()}
                if not items and suggested and suggested["action_id"]:
                    add("toggle_action_task", "تکمیل اقدام", {"action_task_id": suggested["action_id"], "is_completed": True})
            for item in items:
                ident = {"item_id": item["id"]}
                if item["status"] == "active":
                    if not item["linked_action_id"]:
                        add("promote_roadmap_item", "افزودن به برنامهٔ اقدام", ident)
                    if not advisory or force:
                        add("update_roadmap_item_status", "تکمیل گام", {**ident, "status": "completed"})
                        add("update_roadmap_item_status", "کنارگذاشتن گام", {**ident, "status": "dismissed"})
                else:
                    add("update_roadmap_item_status", "بازکردن دوبارهٔ گام", {**ident, "status": "active"})
        elif view == "checkin_progress":
            data = {"checkin": {key: value for key, value in checkin.items() if key != "assessment_at"}}
            add("record_checkin", "ثبت چک‌این", {})
        elif view == "action_checklist":
            tasks = list_actions(conn, owner)
            data = {"items": tasks}
            for task in tasks:
                add("toggle_action_task", "بازکردن اقدام" if task["is_completed"] else "تکمیل اقدام",
                    {"action_task_id": task["id"], "is_completed": not task["is_completed"]})
        elif view == "ledger_summary":
            month = datetime.now(ledger.TEHRAN).strftime("%Y-%m")
            data = {"monthly": ledger.monthly(conn, owner, month), "recent": ledger.list_items(conn, owner, {"limit": 5})["items"]}
        elif view == "assessment_card":
            step, _ = _assessment_step(conn, owner)
            data = {"step": step}
            for choice in step["choices"] if step else ():
                add("answer_assessment_step", choice["label"], {
                    "pack_code": step["pack_code"], "version_code": step["version_code"], "revision": step["revision"],
                    "question_id": step["question_id"], "choice_id": choice["id"],
                })
        elif view == "learning_recommendation":
            item = next((item for item in roadmap["learning"] if item["status"] == "active"), None)
            lesson = None
            if item:
                code = item["linked_course_code"]
                lesson = next((lesson for course in course_catalog(conn, owner) if course["code"] == code
                               for chapter in course["chapters"] for lesson in chapter["lessons"]
                               if lesson["code"] == item["linked_lesson_code"]), None)
                if lesson:
                    add("complete_lesson_step", "ثبت تکمیل درس", {"course": code, "lesson": lesson["code"]})
            data = {"lesson": lesson, "course_code": item["linked_course_code"] if item else None,
                    "worksheet_code": item["linked_worksheet_code"] if item else None}
        elif view == "consultation_package_preview":
            data = consultation_preview(conn, owner, snapshot, enabled)
            add("submit_consultation_request", "تأیید ارسال برای مشاور", {
                "question": question.strip() or "درخواست بررسی پروندهٔ مالی",
                "concern": data["primary_concern"] or "مرور وضعیت و اولویت‌های مالی",
            }, confirmation=True)
        elif view == "plan_quota_status":
            usage = billing_state(conn)
            data = {"usage": usage, "remaining_questions": max(0, usage["plan"]["question_limit"] - usage["questions"]),
                    "remaining_tokens": max(0, usage["plan"]["token_limit"] - usage["tokens"])}
        else:
            continue
        fields["ui_cards"].append({"kind": view, **data})
    return json_value(fields)


def chat_schema_ready(conn):
    row = conn.execute("SELECT to_regclass('coach_l1.coaching_roadmap_items') IS NOT NULL AS ready").fetchone()
    return isinstance(row, dict) and row.get("ready") is True


def proposal_text(question):
    return re.fullmatch(r"پیش نمایش ثبت (.+)", " ".join(_normalized_command(question).split()))


def financial_proposal_turn(conn, owner, scope, question, *, qualitative_facts=()):
    match = proposal_text(question)
    if not match:
        return None
    if not chat_schema_ready(conn) or not preferences(conn, owner)["profile_enabled"]:
        return {"reply": "برای پیشنهاد ثبت، استفاده از پرونده در چت را فعال کنید.", "widgets": []}
    target = match[1]
    if target.startswith("تراکنش "):
        transaction = re.fullmatch(r"تراکنش (درآمد|هزینه) (.+?) در تاریخ (\d{4}-\d{2}-\d{2})", target)
        if not transaction:
            return {"reply": "نوع تراکنش، مبلغ و تاریخ میلادی را بنویسید.", "widgets": []}
        try:
            payload = ledger.transaction({"direction": "income" if transaction[1] == "درآمد" else "expense",
                                          "amount_toman": transaction[2], "occurred_at": transaction[3]})
        except (ValueError, OverflowError):
            return {"reply": "مبلغ یا تاریخ تراکنش معتبر نیست.", "widgets": []}
    else:
        snapshot = latest_snapshot(conn, owner)
        amounts = proposed_amounts(target, snapshot)
        if not amounts and qualitative_facts and len(question.splitlines()) > 1:
            # An explicit proposal can occupy its own line beside independently verified facts.
            first_line = proposal_text(question.splitlines()[0])
            if first_line:
                amounts = proposed_amounts(first_line[1], snapshot)
        if not amounts:
            return {"reply": "مبلغ و فیلد پرونده را برای پیش‌نمایش مشخص کنید.", "widgets": []}
        if snapshot and "monthly_installments" in amounts and memar_summary(conn, owner)["profile"]["debts_json"]:
            return {"reply": "لطفاً اقساط ردیف‌بندی‌شده را در جزئیات بدهی ویرایش کنید.", "widgets": []}
        payload = {"snapshot_id": snapshot["id"] if snapshot else None, "amounts": amounts}
    action = offer(conn, owner, scope, "confirm_financial_proposal", "تأیید ثبت مالی", payload, confirmation=True)
    return {"reply": "مقادیر پیشنهاد ثبت را بررسی و در صورت درستی تأیید کنید.",
            "widgets": [], "ui_cards": [], "chat_actions": [action], "positioning_question": None}


def turn_views(conn, owner, scope, question, decision):
    from .router import is_hypothetical
    if not decision or is_hypothetical(question) or decision.intent in {
        "OUT_OF_SCOPE", "INVESTMENT_SIGNAL_GUARDRAIL", "GREETING_SMALLTALK", "IDENTITY_CAPABILITIES",
    }:
        return {}
    advisory = decision.action == "CALL_RAG" and not decision.fallback_used and decision.conversation_intent != "registration"
    if not decision.requested_views and not advisory:
        return {}
    if not chat_schema_ready(conn):
        return {}
    # Explicit profile views are compact. General advice may add one coaching card.
    result = render_views(conn, owner, scope, decision.requested_views, question=question,
                          advisory=advisory and not decision.requested_views)
    return result if any(result.values()) else {}


def _answer(conn, owner, payload):
    step, draft = _assessment_step(conn, owner, payload["pack_code"])
    if step is None or any(payload[key] != step[key] for key in ("version_code", "revision", "question_id")):
        raise AssessmentConflict()
    if payload["choice_id"] not in {choice["id"] for choice in step["choices"]}:
        raise ValueError("Invalid assessment answer")
    answers = {**(draft["answers_json"] if draft else {}), payload["question_id"]: payload["choice_id"]}
    attempt = {"pack_code": payload["pack_code"], "version_code": payload["version_code"]}
    saved = save_draft(conn, owner, {**attempt, "revision": payload["revision"], "answers": answers})
    if len(answers) == step["total"]:
        saved = submit_assessment(conn, owner, {**attempt, "revision": saved["revision"]})
    return {key: saved[key] for key in ("version_code", "status", "revision", "answers_json", "computed_result_json")}


def _confirm_finances(conn, owner, payload):
    snapshot = latest_snapshot(conn, owner)
    if (snapshot["id"] if snapshot else None) != payload["snapshot_id"]:
        raise ChatCommandError(409, "FINANCIAL_PROPOSAL_STALE")
    return save_snapshot(conn, owner, profile_payload(snapshot, payload["amounts"]))


def _apply(conn, owner, kind, payload, key):
    if kind == "toggle_action_task":
        return set_completed(conn, owner, payload["action_task_id"], {"is_completed": payload["is_completed"]}), ("action_checklist",)
    if kind == "promote_roadmap_item":
        return promote_item_to_action(conn, owner, payload["item_id"]), ("coaching_roadmap", "action_checklist")
    if kind == "update_roadmap_item_status":
        return set_item_status(conn, owner, payload["item_id"], payload["status"]), ("coaching_roadmap",)
    if kind == "record_checkin":
        return record_checkin(conn, owner), ("checkin_progress",)
    if kind == "answer_assessment_step":
        return _answer(conn, owner, payload), ("assessment_card",)
    if kind == "submit_consultation_request":
        return consultation_request(conn, {**payload, "key": str(uuid5(NAMESPACE_URL, key))}), ("consultation_package_preview",)
    if kind == "complete_lesson_step":
        result = record_course(conn, owner, {"course": payload["course"], "item": "lesson-" + payload["lesson"]})
        return {"score": result["score"], **payload}, ("learning_recommendation",)
    if kind == "confirm_financial_proposal":
        if "direction" in payload:
            return ledger.create(conn, owner, payload), ("ledger_summary",)
        return _confirm_finances(conn, owner, payload), ("financial_health_summary",)
    raise ValueError("Invalid action")


def execute_chat_action(conn, owner, command):
    from .cleo import _cancelled, _turn_lock, owner_lock

    request = ACTION_ADAPTER.validate_python(command).model_dump(mode="json")
    key = request["idempotency_key"]
    kind = request["action_type"]
    owner_lock(conn, owner)
    _turn_lock(conn, owner, key)
    if _cancelled(conn, owner, key):
        raise ChatCommandError(409, "CHAT_ACTION_CANCELLED")
    offered = conn.execute(
        """SELECT result FROM coach_l1.coach_turn_receipts
           WHERE owner_id=%s AND idempotency_key=%s""", (owner, request["action_id"]),
    ).fetchone()
    if offered is None or offered["result"] is None:
        raise ChatCommandError(404, "CHAT_ACTION_NOT_FOUND")
    expected = offered["result"]
    if expected != {name: value for name, value in request.items() if name != "confirmed"}:
        raise ChatCommandError(409, "CHAT_ACTION_CONFLICT")
    if expected["requires_confirmation"] and not request["confirmed"]:
        raise ChatCommandError(409, "CHAT_ACTION_CONFIRMATION_REQUIRED")
    existing = conn.execute(
        """SELECT result FROM coach_l1.coach_turn_receipts
           WHERE owner_id=%s AND idempotency_key=%s""", (owner, key),
    ).fetchone()
    if existing is not None:
        return existing["result"]

    result, views = _apply(conn, owner, kind, request["payload"], key)
    refreshed = render_views(conn, owner, key, views, question=request["payload"].get("question", ""), force=True)
    ok = result.get("error") != "profile_incomplete"
    response = json_value({
        "ok": ok, "action_type": kind,
        "summary_fa": "عملیات انجام شد." if ok else "برای ارسال درخواست، پروندهٔ مالی را تکمیل کنید.",
        "result": result, "refreshed_cards": refreshed["ui_cards"], "next_chat_actions": refreshed["chat_actions"],
    })
    conn.execute(
        """INSERT INTO coach_l1.coach_turn_receipts (owner_id,idempotency_key,request_digest,question,result)
           VALUES (%s,%s,%s,%s,%s)""", (owner, key, _digest(request), request["label_fa"], Jsonb(response)),
    )
    return response
