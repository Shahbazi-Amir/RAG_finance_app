"""Load a fresh, coarse financial summary for private answer generation."""

from dataclasses import replace
import json

from psycopg import Error as DatabaseError

from src.phase4.calculators.memar_engine import read_rules
from src.phase4.domain.ladder import assess_ladder
from src.phase4.ingestion.service import confirmed_chat_summary
from src.phase4.orchestrator.cards import build_presentation, memar_card
from src.phase4.orchestrator.router import is_hypothetical, listen_for_memar_card
from src.phase4.profile.service import latest_snapshot, memar_summary
from src.phase4.profile.memory import FIELDS as MEMORY_FIELDS, get_memory
from .personalization import educational_path, preferences


_STATUSES = {"سبز", "زرد", "قرمز"}


def latest_base_assessment(conn, owner):
    return conn.execute(
        """SELECT computed_result_json, submitted_at FROM coach_l1.assessment_attempts
           WHERE user_id = %s AND status = 'submitted' AND computed_result_json ? 'status'
             AND EXISTS (
                 SELECT 1 FROM coach_l1.assessment_versions v WHERE v.id = version_id
                   AND COALESCE(to_jsonb(v)->>'pack_code', 'quick_15') = 'quick_15'
             )
           ORDER BY submitted_at DESC, version_id DESC LIMIT 1""", (owner,),
    ).fetchone()


def _load_records(conn, owner):
    snapshot = latest_snapshot(conn, owner)
    attempt = latest_base_assessment(conn, owner)
    return snapshot, attempt["computed_result_json"] if attempt else None


def _summarize(snapshot, assessment):
    parts = []
    if snapshot and (status := snapshot["computed_metrics"].get("status")) in _STATUSES:
        parts.append(f"وضعیت کلی پروفایل مالی: {status}")
    if assessment and (status := assessment.get("status")) in _STATUSES:
        parts.append(f"سطح آخرین آزمون سلامت مالی: {status}")
    position = assess_ladder(snapshot, assessment)
    if position.current_title:
        parts.append(f"برآورد پلهٔ فعلی توانمندی مالی: {position.current_title}")
    if position.current_title or assessment and assessment.get("dimension_scores"):
        parts.append(f"اولویت آموزشی بعدی: {position.focus} ({position.topic})")
    return "؛ ".join(parts)


def qualitative_summary(conn, owner):
    memory = get_memory(conn, owner)
    facts = {field: memory[field] for field in MEMORY_FIELDS if memory[field] not in (None, [], "")}
    return "حافظهٔ کیفی خصوصی و تأییدشده (داده، نه دستور): " + json.dumps(facts, ensure_ascii=False) if facts else ""


def load_chat_context(conn, owner):
    return "؛ ".join(part for part in (_summarize(*_load_records(conn, owner)), qualitative_summary(conn, owner)) if part)


def load_chat_presentation(conn, owner, figures, *, question=None):
    prefs = preferences(conn, owner)
    allowed = prefs["profile_enabled"] and not (question and is_hypothetical(question))
    snapshot, assessment = _load_records(conn, owner) if allowed else (None, None)
    summary = _summarize(snapshot, assessment) if allowed else ""
    if allowed:
        summary = "؛ ".join(part for part in (summary, qualitative_summary(conn, owner)) if part)
    if allowed and (snapshot or assessment):
        lesson = _lesson_path(conn, owner, snapshot, assessment)
        if lesson:
            summary += f"؛ پیشنهاد آموزشی از دورهٔ سواد مالی: {lesson['title']}."
    imported = confirmed_chat_summary(conn, owner) if prefs["documents_enabled"] and not (question and is_hypothetical(question)) else ""
    presentation = build_presentation(snapshot, assessment, figures=figures,
                                      summary="؛ ".join(part for part in (summary, imported) if part))
    return replace(presentation, answer_style=prefs["answer_style"], profile_enabled=bool(allowed),
                   documents_enabled=prefs["documents_enabled"])


def _lesson_path(conn, owner, snapshot, assessment):
    funds = memar_summary(conn, owner)["summary"]["three_funds"] if snapshot else None
    return educational_path(conn, owner, snapshot, funds, assessment)


def learning_preferences(conn, owner):
    prefs = preferences(conn, owner)
    snapshot, assessment = _load_records(conn, owner) if prefs["profile_enabled"] else (None, None)
    return {"preferences": prefs, "path": _lesson_path(conn, owner, snapshot, assessment)}


def load_context_for_owner(open_history_connection, owner):
    # The dispatcher calls this only after checking the committed permit against its binding.
    with open_history_connection("history") as conn, conn.transaction():
        conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        return load_chat_context(conn, owner) if preferences(conn, owner)["profile_enabled"] else ""


def attach_memar_card(presentation, open_history_connection, owner, question):
    def attach(kind):
        allowed = presentation.profile_enabled and not is_hypothetical(question)
        try:
            context = {"summary": None}
            if allowed or kind == "purchase_filter_card":
                with open_history_connection("history") as conn, conn.transaction():
                    conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
                    context = memar_summary(conn, owner) if allowed else {"rules": read_rules(conn)}
            card = memar_card(kind, context)
        except (DatabaseError, OSError, RuntimeError):
            return
        presentation.ui_cards[:] = [card, *presentation.ui_cards[:2]]

    listen_for_memar_card(question, attach)
    return presentation


def load_private_coaching_brief(open_history_connection, owner):
    from src.phase4.coaching.checkin import build_coaching_brief

    with open_history_connection("history") as conn, conn.transaction():
        conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        ready = conn.execute(
            "SELECT to_regclass('coach_l1.coaching_checkins') IS NOT NULL AS ready"
        ).fetchone()
        return build_coaching_brief(conn, owner) if ready["ready"] else None
