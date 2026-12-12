"""Load a fresh, coarse financial summary for private answer generation."""

from psycopg import Connection, Error as DatabaseError

from src.phase4.domain.ladder import assess_ladder
from src.phase4.ingestion.service import confirmed_chat_summary
from src.phase4.orchestrator.cards import build_presentation, memar_card
from src.phase4.orchestrator.router import listen_for_memar_card
from src.phase4.profile.service import latest_snapshot, memar_summary


_STATUSES = {"سبز", "زرد", "قرمز"}


def _load_records(conn, owner):
    snapshot = latest_snapshot(conn, owner)
    attempt = conn.execute(
        """SELECT computed_result_json FROM coach_l1.assessment_attempts
           WHERE user_id = %s AND status = 'submitted' AND computed_result_json ? 'status'
             AND EXISTS (
                 SELECT 1 FROM coach_l1.assessment_versions v WHERE v.id = version_id
                   AND COALESCE(to_jsonb(v)->>'pack_code', 'quick_15') = 'quick_15'
             )
           ORDER BY submitted_at DESC, version_id DESC LIMIT 1""", (owner,),
    ).fetchone()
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


def load_chat_context(conn, owner):
    return _summarize(*_load_records(conn, owner))


def load_chat_presentation(conn, owner, figures):
    snapshot, assessment = _load_records(conn, owner)
    summary = _summarize(snapshot, assessment)
    if isinstance(conn, Connection):
        try:
            with conn.transaction():
                imported = confirmed_chat_summary(conn, owner)
                summary = "؛ ".join(part for part in (summary, imported) if part)
        except DatabaseError:
            pass
    return build_presentation(snapshot, assessment, figures=figures, summary=summary)


def load_context_for_owner(open_history_connection, owner):
    # The dispatcher calls this only after checking the committed permit against its binding.
    with open_history_connection("history") as conn, conn.transaction():
        conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        return load_chat_context(conn, owner)


def attach_memar_card(presentation, open_history_connection, owner, question):
    def attach(kind):
        try:
            with open_history_connection("history") as conn, conn.transaction():
                conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
                card = memar_card(kind, memar_summary(conn, owner))
        except (DatabaseError, OSError, RuntimeError):
            return
        presentation.ui_cards[:] = [card, *presentation.ui_cards[:2]]

    listen_for_memar_card(question, attach)
    return presentation
