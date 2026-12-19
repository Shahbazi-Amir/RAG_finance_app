"""Owner-scoped structured turns, onboarding and financial event ingestion."""

from hashlib import sha256
import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from src.phase4.actions.service import create_actions, list_actions
from src.phase4.assessments.courses import CATALOG
from src.phase4.calculators.chat_profile import profile_payload
from src.phase4.calculators.currency import MAX_TOMAN, normalize_toman
from src.phase4.calculators.health import monthly_surplus
from src.phase4.calculators.ledger_parser import (
    LedgerEvent, parse_ledger_event, parse_financial_declaration, parse_colloquial_amount,
)
from src.phase4.calculators.chat_profile import _normalized_command
from src.phase4.domain.validator import load_configuration
from src.phase4.profile.service import latest_snapshot, memar_summary, save_snapshot


_KEY = re.compile(r"[A-Za-z0-9_-]{1,128}")
_FIELDS = ("monthly_income", "monthly_expenses", "monthly_installments", "emergency_fund")
_CONCERNS = {"debt": "debt", "reserve": "emergency", "inflation": "savings"}
_EVIDENCE = {"foundations": "ladder", "cash": "budget", "reserve": "reserve",
             "debt": "debt", "saving": "real-value", "choices": "needs", "review": "budget"}


class EventConflict(ValueError):
    """A previously used idempotency key names a different event."""


def owner_lock(conn, owner):
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,25))", (owner,))


def health_widget(snapshot):
    metrics = snapshot["computed_metrics"]
    return {
        "kind": "financial_health",
        "score": metrics["score"],
        "monthly_surplus_toman": str(monthly_surplus(*(snapshot[field+"_toman"] for field in _FIELDS[:3]))),
        "dti": metrics["dti"],
        "emergency_coverage_months": metrics["emergency_coverage_months"],
    }


def checklist_widget(tasks, priority=None):
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    active = [task for task in tasks if task["created_at"] >= cutoff
              or task["completed_at"] and task["completed_at"] >= cutoff]
    active.sort(key=lambda task: (task["is_completed"], priority is not None and task["category"] != priority))
    return {"kind": "action_checklist", "tasks": [
        {key: task[key] for key in ("id", "title", "is_completed")} for task in active[:12]
    ]}


@lru_cache(maxsize=1)
def _taxonomy():
    return load_configuration()[0]


def _micro_quiz(snapshot, target):
    if target is None:
        gaps = snapshot["computed_metrics"].get("gaps", {}) if snapshot else {}
        lesson_code = ("debt" if gaps.get("installment_reduction_toman", 0) > 0 else
                       "reserve" if gaps.get("emergency_fund_shortfall_toman", 0) > 0 else "cash")
        target = ["financial", "cash" if lesson_code == "reserve" else lesson_code, lesson_code]
    if not isinstance(target, list) or len(target) not in (1, 3) or not all(isinstance(part, str) for part in target):
        raise ValueError("invalid course context")
    course = CATALOG.get(target[0])
    if not course:
        raise ValueError("unknown course")
    _, _, chapters = course
    for chapter_code, _, lessons, quiz in chapters:
        for lesson_code, title, tip, _, _ in lessons:
            if len(target) == 1 or target[1:] == [chapter_code, lesson_code]:
                # The reserve lesson shares a chapter with cash, but has its own questions.
                if lesson_code == "reserve":
                    from src.phase4.assessments.courses import reserve_quiz
                    quiz = reserve_quiz
                question, options, correct = quiz[0]
                source = None
                if target[0] == "financial" and lesson_code in _EVIDENCE:
                    taxonomy = _taxonomy()
                    evidence = taxonomy["evidence"][_EVIDENCE[lesson_code]]
                    source = {**taxonomy["sources"][evidence["source"]], "locator": evidence["locator"]}
                    source.pop("filename", None)
                return {"kind": "micro_quiz", "title": title, "tip": tip, "question": question,
                        "options": list(options), "correct": correct, "explanation": "پاسخ درست: "+options[correct]+"، "+tip,
                        "lesson": [target[0], chapter_code, lesson_code], "source": source}
    raise ValueError("unknown lesson")


def ingest_event(conn, owner, payload, *, resolved_event=None):
    if not isinstance(payload, dict) or set(payload) != {"source", "text", "idempotency_key"}:
        raise ValueError("invalid event fields")
    source, text, key = (payload[field] for field in ("source", "text", "idempotency_key"))
    if source not in ("chat", "sms") or not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError("invalid event identity")
    event = resolved_event or parse_ledger_event(text, source)
    if event is None:
        raise ValueError("unrecognized financial event")
    owner_lock(conn, owner)
    existing = conn.execute(
        """SELECT kind, amount_toman, result FROM coach_l1.financial_events
           WHERE owner_id=%s AND source=%s AND idempotency_key=%s""", (owner, source, key),
    ).fetchone()
    if existing:
        if (existing["kind"], existing["amount_toman"]) != (event.kind, event.amount):
            raise EventConflict()
        return existing["result"]

    before = latest_snapshot(conn, owner)
    widget = {"kind": "snapshot_delta", "event_type": event.kind, "source": source,
              "score_before": before["computed_metrics"]["score"] if before else None}
    after = None
    if source == "sms":
        total = conn.execute(
            """SELECT COALESCE(SUM(CASE WHEN kind='credit' THEN amount_toman ELSE -amount_toman END),0) AS total
               FROM coach_l1.financial_events WHERE owner_id=%s AND source='sms'""", (owner,),
        ).fetchone()["total"]
        signed_amount = event.amount if event.kind == "credit" else -event.amount
        widget.update(previous_toman=str(total), new_toman=str(total+signed_amount))
        if before:
            after = save_snapshot(conn, owner, profile_payload(before, {}))
        reply = "رویداد بانکی در دفتر مالی ثبت شد. جمع خالص رویدادهای بانکی در کارت آمده است."
    elif before is None:
        return {"reply": "برای ثبت این تغییر، ابتدا سنجش سریع را تکمیل کنید تا مبنای پرونده مشخص باشد.",
                "widgets": [], "needs_snapshot": True}
    else:
        field = "emergency_fund" if event.kind == "reserve_deposit" else event.kind
        debts = memar_summary(conn, owner)["profile"]["debts_json"] if field == "monthly_installments" else []
        if debts and any(debt["title"] != "کل بدهی ثبت‌شده در چت" for debt in debts):
            return {"reply": "اقساط شما ردیف‌بندی شده‌اند. مبلغ قسط را در بخش بودجه و ترازنامهٔ داشبورد ویرایش کنید.",
                    "widgets": []}
        old_amount = before[field+"_toman"]
        new_amount = old_amount+event.amount if event.kind == "reserve_deposit" else event.amount
        if not 0 <= new_amount <= MAX_TOMAN:
            raise ValueError("financial event total out of range")
        payload = profile_payload(before, {field: new_amount})
        if resolved_event and field == "monthly_expenses":
            payload["monthly_needs_amount"] = str(new_amount)
        if debts:
            payload["debts_json"] = [{**debts[0], "monthly_installment": str(new_amount)}]
        after = save_snapshot(conn, owner, payload)
        widget.update(previous_toman=str(old_amount), new_toman=str(after[field+"_toman"]))
        reply = "تغییر مالی در پرونده ثبت شد. مقدار قبلی و جدید و تغییر امتیاز در کارت آمده است."
    widget["score_after"] = after["computed_metrics"]["score"] if after else None
    widget["score_change"] = widget["score_after"]-widget["score_before"] if after and before else None
    result = {"reply": reply, "widgets": [widget]}
    conn.execute(
        """INSERT INTO coach_l1.financial_events
           (owner_id,source,idempotency_key,kind,amount_toman,snapshot_id,result)
           VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)""",
        (owner, source, key, event.kind, event.amount, after["id"] if after else None, json.dumps(result, ensure_ascii=False)),
    )
    return result


_CLARIFICATION_OPTIONS = {
    "debt": ["کل بدهی", "قسط ماهانه"],
    "need": ["هزینه ضروری ماهانه", "بدهی و قرض", "هدف پس‌انداز و خرید آینده"],
    "installment": ["بدون قسط"],
}


def _clarification(kind, amount):
    prompts = {
        "debt": "این مبلغ را به‌عنوان کل بدهی ثبت کنم یا قسط ماهانه؟ اگر کل بدهی است، قسط ماهانه‌اش چقدر است؟",
        "need": "این مبلغ را در کدام بخش ثبت کنم؟",
        "installment": "قسط ماهانهٔ این بدهی چقدر است؟ اگر قسط ندارد، گزینهٔ بدون قسط را انتخاب کنید.",
    }
    return {"reply": prompts[kind], "widgets": [
        {"kind": "clarification", "options": _CLARIFICATION_OPTIONS[kind]},
    ], "clarification": {"kind": kind, "amount": amount}}


def _save_detailed_declaration(conn, owner, event, installment=None):
    owner_lock(conn, owner)
    before = latest_snapshot(conn, owner)
    if before is None:
        return {"reply": "ابتدا سنجش سریع را تکمیل کنید تا بتوانیم مبلغ را در پرونده ثبت کنیم.",
                "widgets": [], "needs_snapshot": True}
    profile = memar_summary(conn, owner)["profile"]
    kind, amount = event.kind, event.amount
    if kind == "savings_balance":
        old = int(profile["savings_fund_balance"])
        profile["savings_fund_balance"] = str(amount)
    elif kind == "savings_goal":
        meta = profile["funds_meta_json"]
        savings = meta.setdefault("savings", {})
        goals = savings.setdefault("goals", [])
        prefix = "هدف خرید و پس‌انداز ثبت‌شده در چت: "
        old = next((int(goal[len(prefix):-len(" تومان")]) for goal in goals
                    if re.fullmatch(re.escape(prefix) + r"[0-9]+ تومان", goal)), 0)
        savings["goals"] = [goal for goal in goals if not goal.startswith(prefix)] + [f"{prefix}{amount} تومان"]
    else:
        debts = profile["debts_json"]
        title = "کل بدهی ثبت‌شده در چت"
        if any(debt["title"] != title for debt in debts):
            return {"reply": "بدهی‌های شما ردیف‌بندی شده‌اند. لطفاً کل بدهی و اقساط را در بخش بودجه و ترازنامهٔ داشبورد ویرایش کنید.",
                    "widgets": []}
        old = sum(int(debt["balance"]) for debt in debts)
        profile["debts_json"] = [{"title": title, "balance": str(amount), "monthly_installment": str(installment)}]
    after = save_snapshot(conn, owner, profile)
    score_before, score_after = (snapshot["computed_metrics"]["score"] for snapshot in (before, after))
    widget = {"kind": "snapshot_delta", "event_type": kind, "source": "chat",
              "previous_toman": str(old), "new_toman": str(amount),
              "score_before": score_before, "score_after": score_after, "score_change": score_after-score_before}
    widgets = [widget]
    if kind == "total_debt":
        widgets.append({**widget, "event_type": "monthly_installments",
                        "previous_toman": str(before["monthly_installments_toman"]),
                        "new_toman": str(after["monthly_installments_toman"])})
    return {"reply": "تغییر مالی در پرونده ثبت شد.", "widgets": widgets}


def _resolve_clarification(conn, owner, question, key, pending):
    choice = " ".join(_normalized_command(question).strip(" .! ").split())
    choice = re.sub(r"^به عنوان | (?:است|هست|ثبت کن|ثبتش کن)$", "", choice)
    kind, amount = pending["kind"], pending["amount"]
    if kind == "installment":
        parsed = parse_financial_declaration(question)
        installment = 0 if choice in {"بدون قسط", "قسط ندارد", "ندارد"} else parse_colloquial_amount(question)
        if parsed and parsed.kind == "monthly_installments":
            installment = parsed.amount
        elif installment is None:
            match = re.fullmatch(r"(?:قسط|اقساط) ماهانه(?: اش|اش)? (.+)", choice)
            if match:
                installment = parse_colloquial_amount(match[1])
        if installment is not None:
            return _save_detailed_declaration(conn, owner, LedgerEvent("total_debt", amount), installment)
    elif kind == "debt":
        if choice in {"کل بدهی", "کل قرض", "بدهی کل", "کل بدهی ثبت کن"}:
            return _clarification("installment", amount)
        if choice in {"قسط ماهانه", "قسط", "اقساط", "اقساط ماهانه"}:
            event = LedgerEvent("monthly_installments", amount)
            return ingest_event(conn, owner, {"source": "chat", "text": question, "idempotency_key": key}, resolved_event=event)
    elif kind == "need":
        if choice in {"هزینه ضروری ماهانه", "هزینه ماهانه", "هزینه", "خرج"}:
            event = LedgerEvent("monthly_expenses", amount)
            return ingest_event(conn, owner, {"source": "chat", "text": question, "idempotency_key": key}, resolved_event=event)
        if choice in {"بدهی و قرض", "بدهی", "قرض"}:
            return _clarification("debt", amount)
        if choice in {"هدف پس انداز و خرید آینده", "هدف پس انداز", "خرید آینده", "پس انداز"}:
            return _save_detailed_declaration(conn, owner, LedgerEvent("savings_goal", amount))
    return None


def _pending_clarification(conn, owner, conversation_id):
    # The latest actual user message must be the clarification; unrelated turns expire it.
    row = conn.execute(
        """SELECT r.result FROM history_l1.messages m
           LEFT JOIN coach_l1.coach_turn_receipts r ON r.owner_id=m.owner_id AND r.message_id=m.id
           WHERE m.owner_id=%s AND m.conversation_id=%s AND m.role='user'
           ORDER BY m.created_at DESC,m.id DESC LIMIT 1""", (owner, conversation_id),
    ).fetchone()
    return (row["result"] or {}).get("clarification") if row else None


def coach_turn(conn, owner, payload, *, pending=None):
    if not isinstance(payload, dict) or not {"question", "idempotency_key"} <= payload.keys() <= {
        "question", "idempotency_key", "tool", "lesson", "connected", "profile", "concern",
    }:
        raise ValueError("invalid coach turn")
    question, key, tool = payload["question"], payload["idempotency_key"], payload.get("tool")
    connected = payload.get("connected", True)
    if (not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000
            or not isinstance(key, str) or not _KEY.fullmatch(key) or type(connected) is not bool
            or tool not in (None, "health", "actions", "lesson", "onboarding")):
        raise ValueError("invalid coach input")
    if tool is None:
        if not connected:
            return None
        if pending:
            resolved = _resolve_clarification(conn, owner, question, key, pending)
            if resolved is not None:
                return resolved
        declaration = parse_financial_declaration(question)
        if declaration and declaration.kind in {"debt", "need"}:
            return _clarification(declaration.kind, declaration.amount)
        if declaration and declaration.kind == "savings_balance":
            return _save_detailed_declaration(conn, owner, declaration)
        if parse_ledger_event(question, "chat"):
            return ingest_event(conn, owner, {"source": "chat", "text": question, "idempotency_key": key})
        return None
    if tool == "onboarding":
        profile, concern = payload.get("profile"), payload.get("concern")
        if not isinstance(profile, dict) or set(profile) != {*_FIELDS, "currency_input_unit"} or not isinstance(concern, str) or concern not in _CONCERNS:
            raise ValueError("invalid onboarding profile")
        owner_lock(conn, owner)
        digest = sha256(json.dumps([profile, concern], sort_keys=True).encode()).hexdigest()
        previous = conn.execute(
            """SELECT kind,request_digest,result FROM coach_l1.financial_events
               WHERE owner_id=%s AND source='chat' AND idempotency_key=%s""", (owner, key),
        ).fetchone()
        if previous:
            if previous["kind"] != "onboarding" or previous["request_digest"] != digest:
                raise EventConflict()
            return previous["result"]
        before = latest_snapshot(conn, owner)
        details = {"emergency_fund_balance": profile["emergency_fund"]} if before else {}
        snapshot = save_snapshot(conn, owner, {**profile, **details})
        installment_changed = snapshot["monthly_installments_toman"] != normalize_toman(
            profile["monthly_installments"], profile["currency_input_unit"])
        tasks = create_actions(conn, owner, {"generate": True})
        reply = "به مربی هوشمند خوش آمدید. جمع‌بندی مالی و اقدام‌های پیشنهادی شما آماده‌اند."
        if installment_changed:
            reply += " برای اقساط، مجموع ردیف‌های ثبت‌شدهٔ بدهی در داشبورد مبنا قرار گرفت."
        result = {"reply": reply, "widgets": [health_widget(snapshot), checklist_widget(tasks, _CONCERNS[concern])]}
        conn.execute(
            """INSERT INTO coach_l1.financial_events
               (owner_id,source,idempotency_key,kind,amount_toman,snapshot_id,request_digest,result)
               VALUES (%s,'chat',%s,'onboarding',0,%s,%s,%s::jsonb)""",
            (owner, key, snapshot["id"], digest, json.dumps(result, ensure_ascii=False)),
        )
        return result
    snapshot = latest_snapshot(conn, owner) if connected else None
    if tool == "lesson":
        return {"reply": "این درس کوتاه را مرور کنید و یکی از پاسخ‌ها را انتخاب کنید.",
                "widgets": [_micro_quiz(snapshot, payload.get("lesson"))]}
    if not connected:
        return {"reply": "برای دیدن اطلاعات شخصی، اتصال به پروندهٔ مالی را روشن کنید.", "widgets": []}
    if tool == "actions":
        return {"reply": "اقدام‌های هفته را می‌توانید همین‌جا پیگیری کنید.",
                "widgets": [checklist_widget(list_actions(conn, owner))]}
    if snapshot:
        return {"reply": "این آخرین تصویر ثبت‌شده از وضعیت مالی شماست.", "widgets": [health_widget(snapshot)]}
    return {"reply": "با سنجش سریع، نخستین تصویر مالی‌تان را بسازید.", "widgets": [], "needs_snapshot": True}


def _active_conversation(conn, owner, conversation_id):
    from src.phase3.storage.postgres.repository import NotFound

    if conn.execute(
        """SELECT id FROM history_l1.conversations WHERE owner_id=%s AND id=%s
           AND state='active' AND deleted_at IS NULL FOR SHARE""",
        (owner, conversation_id),
    ).fetchone() is None:
        raise NotFound("NOT_FOUND")


def _turn_lock(conn, owner, key):
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,26))",
                 (json.dumps([owner, key]),))


def _cancelled(conn, owner, key):
    return conn.execute(
        """SELECT 1 FROM coach_l1.coach_turn_cancellations
           WHERE owner_id=%s AND idempotency_key=%s""", (owner, key),
    ).fetchone() is not None


def coach_turn_with_receipt(conn, owner, payload):
    """Commit a structured reply and its receipt in the same owner transaction."""
    if not isinstance(payload, dict):
        raise ValueError("invalid coach turn")
    key, question = payload.get("idempotency_key"), payload.get("question")
    if not isinstance(key, str) or not _KEY.fullmatch(key) or not isinstance(question, str):
        raise ValueError("invalid coach identity")
    linked = "conversation_id" in payload
    conversation_id = payload.get("conversation_id")
    if linked and conversation_id is not None and (
        not isinstance(conversation_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", conversation_id)
    ):
        raise ValueError("invalid conversation")
    digest = sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    _turn_lock(conn, owner, key)
    if _cancelled(conn, owner, key):
        raise EventConflict()
    previous = conn.execute(
        """SELECT request_digest, result, conversation_id FROM coach_l1.coach_turn_receipts
           WHERE owner_id=%s AND idempotency_key=%s""", (owner, key),
    ).fetchone()
    if previous:
        if previous["request_digest"] != digest:
            raise EventConflict()
        if previous["conversation_id"] is not None:
            _active_conversation(conn, owner, previous["conversation_id"])
        return previous["result"]

    if linked and conversation_id is not None:
        _active_conversation(conn, owner, conversation_id)
    command = {field: value for field, value in payload.items() if field != "conversation_id"}
    owner_lock(conn, owner)
    pending = _pending_clarification(conn, owner, conversation_id) if conversation_id else None
    result = coach_turn(conn, owner, command, pending=pending)
    message_id = None
    if linked and result is not None:
        from src.phase3.storage.postgres.repository import send_t1, uid

        request = {
            "kind": "send_message_request", "contract_version": "product.v1",
            "requested_conversation_id": conversation_id,
            "client_message_id": "coach_" + sha256(key.encode()).hexdigest()[:32],
            "idempotency_key": key, "question": question.strip(),
        }
        receipt = send_t1(conn, owner, request, uid(), uid())
        conversation_id = receipt["resolved_conversation_id"]
        message_id = receipt["message_id"]
        result = {**result, "history": {"conversation_id": conversation_id, "message_id": message_id}}
    else:
        conversation_id = None
    conn.execute(
        """INSERT INTO coach_l1.coach_turn_receipts
           (owner_id,idempotency_key,request_digest,question,result,conversation_id,message_id)
           VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s)""",
        (owner, key, digest, question.strip(), json.dumps(result, ensure_ascii=False), conversation_id, message_id),
    )
    return result


def coach_turn_receipt(conn, owner, key):
    """A missing receipt is an uncertain outcome; the read never executes a turn."""
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError("invalid coach identity")
    row = conn.execute(
        """SELECT question, result, conversation_id FROM coach_l1.coach_turn_receipts
           WHERE owner_id=%s AND idempotency_key=%s""", (owner, key),
    ).fetchone()
    if row and row["conversation_id"] is not None:
        _active_conversation(conn, owner, row["conversation_id"])
    if row:
        return {"state": "READY", "question": row["question"], "result": row["result"]}
    return {"state": "CANCELLED" if _cancelled(conn, owner, key) else "UNKNOWN"}


def cancel_coach_turn(conn, owner, payload):
    if not isinstance(payload, dict) or set(payload) != {"idempotency_key"}:
        raise ValueError("invalid cancellation")
    key = payload["idempotency_key"]
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError("invalid coach identity")
    _turn_lock(conn, owner, key)
    status = coach_turn_receipt(conn, owner, key)
    if status["state"] != "UNKNOWN":
        return status
    conn.execute(
        """INSERT INTO coach_l1.coach_turn_cancellations(owner_id,idempotency_key)
           VALUES (%s,%s) ON CONFLICT DO NOTHING""", (owner, key),
    )
    return {"state": "CANCELLED"}


def coach_history(conn, owner, conversation_id, message_ids):
    """Project coach results onto user message IDs in the authorized History page."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", conversation_id) or not 1 <= len(message_ids) <= 100 or (
        len(message_ids) != len(set(message_ids)) or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", mid) for mid in message_ids)
    ):
        raise ValueError("invalid history page")
    _active_conversation(conn, owner, conversation_id)
    rows = conn.execute(
        """SELECT message_id, result FROM coach_l1.coach_turn_receipts
           WHERE owner_id=%s AND conversation_id=%s AND message_id=ANY(%s)""",
        (owner, conversation_id, message_ids),
    ).fetchall()
    return {"conversation_id": conversation_id, "owner_user_id": owner,
            "results": {row["message_id"]: row["result"] for row in rows}}
