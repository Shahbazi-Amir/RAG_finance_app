"""Owner-scoped structured turns, onboarding and financial event ingestion."""

from hashlib import sha256
import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from src.phase4.actions.service import create_actions, list_actions
from src.phase4.assessments.courses import CATALOG
from src.phase4.calculators.chat_profile import profile_payload
from src.phase4.calculators.currency import MAX_TOMAN, normalize_toman, format_toman
from src.phase4.calculators.health import monthly_surplus
from src.phase4.calculators.ledger_parser import (
    LedgerEvent, parse_ledger_event, parse_financial_declaration, parse_financial_declarations, parse_colloquial_amount,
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


def ingest_event(conn, owner, payload, *, resolved_event=None, mode="replace", essential_value=None):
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
        if debts and resolved_event is None and any(debt["title"] != "کل بدهی ثبت‌شده در چت" for debt in debts):
            return {"reply": "اقساط شما ردیف‌بندی شده‌اند. مبلغ قسط را در بخش بودجه و ترازنامهٔ داشبورد ویرایش کنید.",
                    "widgets": []}
        old_amount = before[field+"_toman"]
        new_amount = old_amount+event.amount if event.kind == "reserve_deposit" else event.amount
        if not 0 <= new_amount <= MAX_TOMAN:
            raise ValueError("financial event total out of range")
        payload = profile_payload(before, {field: new_amount})
        if resolved_event and resolved_event.essential and field == "monthly_expenses":
            payload["monthly_needs_amount"] = str(new_amount if essential_value is None else essential_value)
        if debts:
            if resolved_event is None:
                payload["debts_json"] = [{**debts[0], "monthly_installment": str(new_amount)}]
            else:
                payload["debts_json"] = _aggregate_installments(debts, old_amount, new_amount, mode)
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


_DEBT_PURPOSES = ["قرض شخصی", "وام بانکی", "بدهی خرید و چک", "قسطی است"]
_CONFLICT_OPTIONS = [
    "جایگزین مقدار قبلی شود (بازنویسی)",
    "به مقدار قبلی اضافه شود",
    "انصراف / ویرایش دستی در داشبورد",
]
_FIELD_LABELS = {
    "monthly_income": "درآمد ماهانه", "monthly_expenses": "هزینه ماهانه",
    "monthly_installments": "مجموع اقساط ماهانه", "emergency_fund": "صندوق اضطراری",
    "savings_balance": "موجودی صندوق پس‌انداز", "savings_goal": "هدف پس‌انداز و خرید آینده",
}
_GOAL_PREFIX = "هدف خرید و پس‌انداز ثبت‌شده در چت: "
_AGGREGATE_INSTALLMENTS = "اقساط ماهانه ثبت‌شده در چت"


def _debt_title(purpose):
    return "بدهی بابت " + purpose


def _debt_row(debts, title):
    return next((row for row in debts if row["title"] == title), None)


def _new_debt(title):
    return {"title": title, "balance": "0", "monthly_installment": "0"}


def _aggregate_installments(debts, old, new, mode):
    """Preserve balances and other debt metadata when the user confirms an aggregate edit."""
    active = [row for row in debts if int(row["monthly_installment"])]
    if mode == "replace" and len(active) == 1:
        active[0]["monthly_installment"] = str(new)
        return debts
    aggregate = _debt_row(debts, _AGGREGATE_INSTALLMENTS)
    if aggregate is None:
        aggregate = _new_debt(_AGGREGATE_INSTALLMENTS)
        debts.append(aggregate)
    if mode == "replace":
        for row in debts:
            row["monthly_installment"] = "0"
        aggregate["monthly_installment"] = str(new)
    else:
        aggregate["monthly_installment"] = str(int(aggregate["monthly_installment"]) + new - old)
    return debts


def _task_label(task):
    if task["kind"] == "monthly_expenses" and task.get("essential"):
        return "هزینه ضروری ماهانه"
    if task["kind"] == "debt_balance":
        return _debt_title(task["purpose"])
    if task["kind"] == "debt_installment_amount":
        return "قسط ماهانهٔ " + _debt_title(task["purpose"])
    return _FIELD_LABELS.get(task["kind"], task["kind"])


def _old_amount(task, snapshot, profile):
    kind = task["kind"]
    if kind in _FIELDS:
        old = int(snapshot[kind + "_toman"])
        if kind == "monthly_expenses" and task.get("essential"):
            return old or int(profile["monthly_needs_amount"])
        return old
    if kind == "savings_balance":
        return int(profile["savings_fund_balance"])
    if kind == "savings_goal":
        goals = profile["funds_meta_json"].get("savings", {}).get("goals", [])
        return next((int(goal[len(_GOAL_PREFIX):-len(" تومان")]) for goal in goals
                     if re.fullmatch(re.escape(_GOAL_PREFIX) + r"[0-9]+ تومان", goal)), 0)
    if kind in {"debt_balance", "debt_installment_amount"}:
        row = _debt_row(profile["debts_json"], _debt_title(task["purpose"]))
        field = "balance" if kind == "debt_balance" else "monthly_installment"
        return int(row[field]) if row else 0
    raise ValueError("invalid financial field")


def _save_detailed_task(conn, owner, task, value, old, before, profile):
    kind = task["kind"]
    if kind == "savings_balance":
        profile["savings_fund_balance"] = str(value)
    elif kind == "savings_goal":
        savings = profile["funds_meta_json"].setdefault("savings", {})
        goals = savings.setdefault("goals", [])
        savings["goals"] = [goal for goal in goals if not goal.startswith(_GOAL_PREFIX)] + [f"{_GOAL_PREFIX}{value} تومان"]
    else:
        debts = profile["debts_json"]
        if not debts and before["monthly_installments_toman"]:
            # An unrelated debt must not erase the existing legacy installment total.
            legacy = _new_debt(_AGGREGATE_INSTALLMENTS)
            legacy["monthly_installment"] = str(before["monthly_installments_toman"])
            debts.append(legacy)
        title = _debt_title(task["purpose"])
        row = _debt_row(debts, title)
        if row is None:
            row = _new_debt(title)
            debts.append(row)
        field = "balance" if kind == "debt_balance" else "monthly_installment"
        row[field] = str(value)
    after = save_snapshot(conn, owner, profile)
    score_before, score_after = (snapshot["computed_metrics"]["score"] for snapshot in (before, after))
    widget = {"kind": "snapshot_delta",
              "event_type": {"debt_balance": "total_debt", "debt_installment_amount": "monthly_installments"}.get(kind, kind),
              "label": _task_label(task), "source": "chat",
              "previous_toman": str(old), "new_toman": str(value),
              "score_before": score_before, "score_after": score_after, "score_change": score_after-score_before}
    return {"reply": _task_label(task) + " ثبت شد.", "widgets": [widget]}


def _clarification_prompt(task, remaining):
    kind, amount = task["kind"], task.get("amount")
    amount_text = format_toman(amount) if amount is not None else "این بدهی"
    if kind == "ownership":
        reply = f"آیا مبلغ {amount_text} برای پروندهٔ مالی خودتان است؟"
        options = ["ثبت در پرونده من", "مثال آموزشی / انصراف"]
    elif kind == "debt":
        reply = f"بدهی {amount_text} بابت چیست؟" if amount is not None else "این بدهی بابت چیست؟"
        options = _DEBT_PURPOSES
    elif kind == "need":
        reply = f"مبلغ {amount_text} را در کدام بخش ثبت کنم؟"
        options = ["هزینه ضروری ماهانه", "بدهی و قرض", "هدف پس‌انداز و خرید آینده"]
    elif kind == "debt_amount":
        reply = f"مبلغ {_debt_title(task['purpose'])} چقدر است؟"
        options = [_CONFLICT_OPTIONS[2]]
    elif kind == "installment":
        reply = f"قسط ماهانهٔ {_debt_title(task.get('purpose', 'تعهد قسطی'))} چقدر است؟"
        options = ["بدون قسط", _CONFLICT_OPTIONS[2]]
    else:
        event = task["event"]
        reply = (f"{_task_label(event)} قبلاً {format_toman(task['old'])} ثبت شده است. "
                 f"مبلغ جدید {format_toman(event['amount'])} است. چگونه ثبت شود؟")
        if event["kind"] == "monthly_installments":
            reply += " در صورت بازنویسی، مجموع اقساط ثبت می‌شود و در صورت نیاز ردیف‌های اقساط تجمیع می‌شوند."
        if event.get("essential") and task.get("old_needs") not in {None, 0, task["old"]}:
            reply += f" مبلغ ضروری ثبت‌شده در بودجه نیز {format_toman(task['old_needs'])} است."
        options = _CONFLICT_OPTIONS
    return {"reply": reply, "widgets": [{"kind": "clarification", "options": options}],
            "clarification": {**task, "remaining": remaining}}


def _process_financial_tasks(conn, owner, question, key, tasks, *, notice=""):
    """Register clear zero-base items and retain every unresolved item in the receipt."""
    owner_lock(conn, owner)
    expanded = []
    for task in tasks:
        if task["kind"] != "debt_installment":
            expanded.append(task)
            continue
        purpose = "تعهد قسطی"
        if task["amount"] is not None:
            expanded.append({"kind": "debt_balance", "amount": task["amount"], "purpose": purpose})
        expanded.append({"kind": "installment", "amount": task["amount"], "purpose": purpose})
    tasks = expanded
    replies = [notice] if notice else []
    widgets, waiting = [], []
    needs_snapshot = False
    for index, task in enumerate(tasks):
        if task["kind"] == "reserve_deposit":
            event_key = key if len(tasks) == 1 else "coach-" + sha256(f"{key}:{index}".encode()).hexdigest()
            result = ingest_event(conn, owner, {"source": "chat", "text": question, "idempotency_key": event_key},
                                  resolved_event=LedgerEvent("reserve_deposit", task["amount"]))
            replies.append(result["reply"])
            widgets.extend(result["widgets"])
            continue
        if task["kind"] in {"debt", "need", "debt_amount", "installment", "conflict", "ownership"}:
            waiting.append(task)
            continue
        before = latest_snapshot(conn, owner)
        if before is None:
            needs_snapshot = True
            waiting.append(task)
            continue
        profile = memar_summary(conn, owner)["profile"]
        old = _old_amount(task, before, profile)
        mode = task.get("mode")
        old_needs = int(profile["monthly_needs_amount"]) if task.get("essential") else None
        conflict = {"kind": "conflict", "amount": task["amount"], "old": old, "old_needs": old_needs,
                    "event": {k: v for k, v in task.items() if k not in {"mode", "confirmed_old", "confirmed_needs"}}}
        if (mode is None and (old or old_needs)) or (
            mode is not None and (old != task.get("confirmed_old") or old_needs != task.get("confirmed_needs"))
        ):
            waiting.append(conflict)
            continue
        value = old + task["amount"] if mode == "add" else task["amount"]
        essential_value = (old_needs + task["amount"] if mode == "add" and old_needs else value) if task.get("essential") else None
        if not 0 <= value <= MAX_TOMAN or essential_value is not None and not 0 <= essential_value <= MAX_TOMAN:
            waiting.append(conflict)
            replies.append("جمع این دو مبلغ از محدودهٔ قابل ثبت بیشتر است.")
            continue
        if task["kind"] in _FIELDS:
            event_key = key if len(tasks) == 1 else "coach-" + sha256(f"{key}:{index}".encode()).hexdigest()
            result = ingest_event(conn, owner, {"source": "chat", "text": question, "idempotency_key": event_key},
                                  resolved_event=LedgerEvent(task["kind"], value, essential=task.get("essential", False)), mode=mode or "replace", essential_value=essential_value)
        else:
            result = _save_detailed_task(conn, owner, task, value, old, before, profile)
        if result["widgets"] and essential_value is not None and (old_needs != before["monthly_expenses_toman"] or essential_value != value):
            result["widgets"].append({**result["widgets"][0], "label": "هزینه ضروری ماهانه در بودجه",
                                      "previous_toman": str(old_needs), "new_toman": str(essential_value)})
        recorded = essential_value if essential_value is not None else value
        replies.append(f"{_task_label(task)}: {format_toman(recorded)} ثبت شد." if result["widgets"] else result["reply"])
        widgets.extend(result["widgets"])
    if needs_snapshot:
        return {"reply": "برای ثبت مبالغ روشن، ابتدا سنجش سریع را تکمیل کنید.", "widgets": widgets,
                "needs_snapshot": True, "clarification": {"kind": "await_snapshot", "remaining": waiting}}
    if len(" ".join(replies)) > 3000:
        replies = ["مبالغ روشن ثبت شدند؛ مقدار هر قلم در کارت‌های زیر آمده است."]
    if waiting:
        first = waiting[0]
        if first["kind"] == "conflict":
            before = latest_snapshot(conn, owner)
            profile = memar_summary(conn, owner)["profile"]
            first = {**first, "old": _old_amount(first["event"], before, profile),
                     "old_needs": int(profile["monthly_needs_amount"]) if first["event"].get("essential") else None}
        prompt = _clarification_prompt(first, waiting[1:])
        return {**prompt, "reply": " ".join([*replies, prompt["reply"]]), "widgets": [*widgets, *prompt["widgets"]]}
    return {"reply": " ".join(replies) or "درخواست ثبت بررسی شد.", "widgets": widgets}


def _resolve_clarification(conn, owner, question, key, pending):
    choice = " ".join(_normalized_command(question).strip(" .! ").split())
    choice = re.sub(r"^به عنوان | (?:است|هست|ثبت کن|ثبتش کن)$", "", choice)
    choice = {"قرض شخصیه": "قرض شخصی", "قرض شخصی است": "قرض شخصی",
              "وام بانکیه": "وام بانکی", "وام بانکی است": "وام بانکی",
              "چک": "بدهی خرید و چک", "بدهی خرید": "بدهی خرید و چک",
              "قسطیه": "قسطی است"}.get(choice, choice)
    kind, amount = pending["kind"], pending.get("amount")
    remaining = pending.get("remaining", [])
    tasks, notice = None, ""
    if kind == "ownership":
        if choice in {"ثبت در پرونده من", "بله", "مال خودم"}:
            tasks = [pending["event"]]
        elif choice in {"مثال آموزشی / انصراف", "انصراف", "خیر"}:
            tasks, notice = [], "مبلغ در پرونده ثبت نشد."
    elif kind == "conflict":
        if choice in {_CONFLICT_OPTIONS[0], "بازنویسی", "جایگزین", "جایگزین شود"}:
            tasks = [{**pending["event"], "mode": "replace", "confirmed_old": pending["old"], "confirmed_needs": pending.get("old_needs")}]
        elif choice in {_CONFLICT_OPTIONS[1], "اضافه شود", "اضافه کن", "جمع"}:
            tasks = [{**pending["event"], "mode": "add", "confirmed_old": pending["old"], "confirmed_needs": pending.get("old_needs")}]
        elif choice in {_CONFLICT_OPTIONS[2], "انصراف", "ویرایش دستی"}:
            tasks, notice = [], "این تغییر لغو شد؛ می‌توانید مبلغ را در داشبورد ویرایش کنید."
    elif kind == "debt":
        if choice in _DEBT_PURPOSES or choice == "قسطی":
            purpose = "تعهد قسطی" if choice in {"قسطی است", "قسطی"} else choice
            tasks = []
            if amount is not None:
                tasks.append({"kind": "debt_balance", "amount": amount, "purpose": purpose})
            elif purpose != "تعهد قسطی":
                tasks.append({"kind": "debt_amount", "purpose": purpose, "amount": None})
            if purpose == "تعهد قسطی":
                tasks.append({"kind": "installment", "amount": amount, "purpose": purpose})
        elif choice in {"قسط ماهانه", "قسط", "اقساط", "اقساط ماهانه"} and amount is not None:
            # Previously displayed quick replies remain usable after the upgrade.
            tasks = [{"kind": "monthly_installments", "amount": amount}]
        elif choice in {"کل بدهی", "کل قرض", "بدهی کل"}:
            tasks = [{"kind": "debt", "amount": amount}]
    elif kind in {"installment", "debt_amount"}:
        if choice in {_CONFLICT_OPTIONS[2], "انصراف", "ویرایش دستی"}:
            tasks, notice = [], "ثبت این مبلغ لغو شد."
        else:
            value = parse_colloquial_amount(question)
            if kind == "installment":
                parsed = parse_financial_declaration(question)
                if choice in {"بدون قسط", "قسط ندارد", "ندارد"}:
                    value = 0
                elif parsed and parsed.kind == "monthly_installments":
                    value = parsed.amount
                elif value is None:
                    match = re.fullmatch(r"(?:قسط|اقساط) ماهانه(?: اش|اش)? (.+)", choice)
                    if match:
                        value = parse_colloquial_amount(match[1])
            if value is not None:
                purpose = pending.get("purpose", "تعهد قسطی")
                tasks = [{"kind": "debt_installment_amount" if kind == "installment" else "debt_balance",
                          "purpose": purpose, "amount": value}]
                if kind == "installment" and "purpose" not in pending and amount is not None:
                    tasks.insert(0, {"kind": "debt_balance", "purpose": purpose, "amount": amount})
    elif kind == "need":
        if choice in {"هزینه ضروری ماهانه", "هزینه ماهانه", "هزینه", "خرج"}:
            tasks = [{"kind": "monthly_expenses", "amount": amount, "essential": True}]
        elif choice in {"بدهی و قرض", "بدهی", "قرض"}:
            tasks = [{"kind": "debt", "amount": amount}]
        elif choice in {"هدف پس انداز و خرید آینده", "هدف پس انداز", "خرید آینده", "پس انداز"}:
            tasks = [{"kind": "savings_goal", "amount": amount}]
    if tasks is None:
        return None
    return _process_financial_tasks(conn, owner, question, key, [*tasks, *remaining], notice=notice)


def _pending_clarification(conn, owner, conversation_id, exclude_message=None):
    # The latest actual user message must be the clarification; unrelated turns expire it.
    row = conn.execute(
        """SELECT r.result, m.id FROM history_l1.messages m
           LEFT JOIN coach_l1.coach_turn_receipts r ON r.owner_id=m.owner_id AND r.message_id=m.id
           WHERE m.owner_id=%s AND m.conversation_id=%s AND m.role='user'
             AND (%s::text IS NULL OR m.id<>%s)
           ORDER BY m.created_at DESC,m.id DESC LIMIT 1""", (owner, conversation_id, exclude_message, exclude_message),
    ).fetchone()
    return ((row["result"] or {}).get("clarification"), row["id"]) if row else (None, None)


def _financial_turn(conn, owner, payload, *, pending=None, understanding=None, defer_advisory=False):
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
        from .router import is_hypothetical
        from .understanding import DeterministicTurnUnderstandingProvider, claim_to_event
        if not connected:
            return None
        decision = understanding or DeterministicTurnUnderstandingProvider().route(question)
        if defer_advisory and decision.conversation_intent == "mixed":
            return None
        if pending:
            resolved = _resolve_clarification(conn, owner, question, key, pending)
            if resolved is not None:
                return resolved
        if is_hypothetical(question):
            return None
        if decision.intent != "OUT_OF_SCOPE":
            from .chat_actions import financial_proposal_turn
            proposal = financial_proposal_turn(
                conn, owner, key, question, qualitative_facts=decision.qualitative_facts)
            if proposal is not None:
                return proposal
        declarations = parse_financial_declarations(question) if understanding is None or decision.fallback_used else ()
        if declarations or decision.financial_claims:
            tasks = [{"kind": event.kind, "amount": event.amount, "essential": event.essential} for event in declarations]
            if not tasks:
                for claim in decision.financial_claims:
                    event = claim_to_event(claim)
                    if event is None or claim.ownership not in {"self", "unclear"}:
                        continue
                    task = {"kind": event.kind, "amount": event.amount}
                    if claim.ownership == "unclear":
                        task = {"kind": "ownership", "amount": event.amount, "event": task}
                    tasks.append(task)
            if not tasks:
                return None
            if pending:
                # A new financial declaration must not discard an earlier unresolved item.
                previous_tasks = [] if pending["kind"] == "await_snapshot" else [{k: v for k, v in pending.items() if k != "remaining"}]
                tasks = [*tasks, *previous_tasks, *pending.get("remaining", [])]
            result = _process_financial_tasks(conn, owner, question, key, tasks)
            if decision.advisory_query:
                result["advisory_query"] = decision.advisory_query
            return result
        event = parse_ledger_event(question, "chat")
        if event and event.kind == "reserve_deposit":
            return ingest_event(conn, owner, {"source": "chat", "text": question, "idempotency_key": key})
        if event:
            return _process_financial_tasks(conn, owner, question, key, [{"kind": event.kind, "amount": event.amount}])
        if pending and pending["kind"] != "await_snapshot":
            if _normalized_command(question).strip(" .! ") == "انصراف":
                return _process_financial_tasks(conn, owner, question, key, pending.get("remaining", []), notice="ثبت این قلم لغو شد.")
            prompt = _clarification_prompt({k: v for k, v in pending.items() if k != "remaining"}, pending.get("remaining", []))
            return {**prompt, "reply": "برای ادامهٔ ثبت، لطفاً پاسخ این پرسش را مشخص کنید یا بنویسید انصراف. " + prompt["reply"]}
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
        if pending and pending["kind"] == "await_snapshot":
            resumed = _process_financial_tasks(conn, owner, question, "resume-"+sha256(key.encode()).hexdigest(), pending["remaining"])
            result = {**resumed, "reply": reply + " " + resumed["reply"], "widgets": [*result["widgets"], *resumed["widgets"]]}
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


def coach_turn(conn, owner, payload, *, pending=None, understanding=None, defer_advisory=False):
    from .understanding import DeterministicTurnUnderstandingProvider
    from src.phase4.profile.memory import apply_chat_facts

    decision = understanding
    if (decision is None and isinstance(payload, dict) and payload.get("tool") is None
            and isinstance(payload.get("question"), str) and payload.get("connected", True) is True):
        decision = DeterministicTurnUnderstandingProvider().route(payload["question"])
    result = _financial_turn(conn, owner, payload, pending=pending, understanding=decision,
                             defer_advisory=defer_advisory)
    if (decision is None or payload.get("tool") is not None or not payload.get("connected", True)
            or defer_advisory and decision.conversation_intent == "mixed"):
        return result
    from .chat_actions import turn_views
    if not (result and result.get("chat_actions")):
        projection = turn_views(conn, owner, payload["idempotency_key"], payload["question"], decision)
        if projection:
            if result is None:
                result = {"reply": decision.reply_text or "", "widgets": []}
            if decision.action == "CALL_RAG":
                result["continue_advisory"] = True
            result.update(projection)
        elif decision.requested_views and result is None:
            result = {"reply": "برای نمایش این نما، استفاده از پرونده در چت را فعال کنید.", "widgets": []}
    changed = apply_chat_facts(conn, owner, decision, payload["question"])
    if not changed:
        return result
    labels = {"occupation": "شغل", "income_stability": "نوع درآمد", "family_status": "وضعیت خانواده",
              "dependents_count": "افراد تحت تکفل", "housing_status": "وضعیت مسکن", "primary_concern": "دغدغه مالی",
              "goals_json": "اهداف مالی", "constraints_json": "محدودیت‌های مالی"}
    notice = "در حافظهٔ مالی شما ثبت شد: " + "، ".join(labels[field] for field in changed) + "."
    result = {**(result or {"reply": "", "widgets": []}), "memory_updates": changed}
    result["reply"] = "\n\n".join(text for text in (result["reply"], notice) if text)
    if decision.advisory_query:
        result["advisory_query"] = decision.advisory_query
    return result


def coach_turn_with_receipt(conn, owner, payload, *, understanding=None, defer_advisory=True):
    """Commit a structured reply and its receipt in the same owner transaction."""
    if not isinstance(payload, dict):
        raise ValueError("invalid coach turn")
    key, question = payload.get("idempotency_key"), payload.get("question")
    if (not isinstance(key, str) or not _KEY.fullmatch(key) or key.startswith(("cg3-", "offer-"))
            or not isinstance(question, str)):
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
    reference = payload.get("clarification_message_id")
    if reference is not None and (not isinstance(reference, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", reference)):
        raise ValueError("invalid clarification reference")
    command = {field: value for field, value in payload.items() if field not in {"conversation_id", "clarification_message_id"}}
    if payload.get("tool") in (None, "onboarding"):
        owner_lock(conn, owner)
    pending, pending_message = _pending_clarification(conn, owner, conversation_id) if conversation_id else (None, None)
    if reference and (reference != pending_message or not pending):
        result = {"reply": "این گزینه مربوط به پاسخ قبلی است. لطفاً از آخرین پاسخ ابهام‌زدایی استفاده کنید.", "widgets": []}
        if pending and pending["kind"] != "await_snapshot":
            prompt = _clarification_prompt({k: v for k, v in pending.items() if k != "remaining"}, pending.get("remaining", []))
            result = {**prompt, "reply": result["reply"] + " " + prompt["reply"]}
    else:
        result = coach_turn(conn, owner, command, pending=pending, understanding=understanding, defer_advisory=defer_advisory)
        if reference and result is None:
            result = {"reply": "این انتخاب برای پرسش فعلی معتبر نیست. لطفاً یکی از گزینه‌های نمایش‌داده‌شده را انتخاب کنید.", "widgets": []}
            if pending and pending["kind"] != "await_snapshot":
                prompt = _clarification_prompt({k: v for k, v in pending.items() if k != "remaining"}, pending.get("remaining", []))
                result = {**prompt, "reply": result["reply"] + " " + prompt["reply"]}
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


def financial_gate_for_message(conn, owner, conversation_id, message_id, question, understanding):
    """Apply the shared financial gate to a committed, owner-scoped History message."""
    conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
    owner_lock(conn, owner)
    _active_conversation(conn, owner, conversation_id)
    key = "dispatch-" + sha256(message_id.encode()).hexdigest()
    existing = conn.execute(
        """SELECT result FROM coach_l1.coach_turn_receipts
           WHERE owner_id=%s AND message_id=%s""", (owner, message_id),
    ).fetchone()
    if existing:
        return existing["result"]
    pending, _ = _pending_clarification(conn, owner, conversation_id, message_id)
    result = coach_turn(conn, owner, {"question": question, "idempotency_key": key},
                        pending=pending, understanding=understanding)
    if result is None:
        return None
    result = {**result, "history": {"conversation_id": conversation_id, "message_id": message_id}}
    conn.execute(
        """INSERT INTO coach_l1.coach_turn_receipts
           (owner_id,idempotency_key,request_digest,question,result,conversation_id,message_id)
           VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s)""",
        (owner, key, sha256(question.encode()).hexdigest(), question.strip(),
         json.dumps(result, ensure_ascii=False), conversation_id, message_id),
    )
    return result


def preview_financial_gate(conn, owner, key, question, prior_keys, understanding):
    """Resolve the preview's conversation from its previously issued owner receipts."""
    prior = conn.execute(
        """SELECT conversation_id FROM coach_l1.coach_turn_receipts
           WHERE owner_id=%s AND idempotency_key=ANY(%s) AND conversation_id IS NOT NULL
           ORDER BY created_at DESC LIMIT 1""", (owner, list(prior_keys)),
    ).fetchone() if prior_keys else None
    if not isinstance(prior, dict):
        prior = None
    from .chat_actions import proposal_text
    if not (prior or understanding.financial_claims or understanding.qualitative_facts
            or parse_financial_declarations(question) or proposal_text(question)):
        return None
    return coach_turn_with_receipt(conn, owner, {"question": question, "idempotency_key": key,
                                              "conversation_id": prior["conversation_id"] if prior else None},
                                   understanding=understanding, defer_advisory=False)


def coach_turn_receipt(conn, owner, key):
    """A missing receipt is an uncertain outcome; the read never executes a turn."""
    if not isinstance(key, str) or not _KEY.fullmatch(key) or key.startswith(("cg3-", "offer-")):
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
    if key.startswith("cg3-"):
        done = conn.execute(
            "SELECT 1 FROM coach_l1.coach_turn_receipts WHERE owner_id=%s AND idempotency_key=%s",
            (owner, key),
        ).fetchone()
        if done:
            return {"state": "READY"}
        status = {"state": "UNKNOWN"}
    else:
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
