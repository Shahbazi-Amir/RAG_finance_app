"""Load a fresh, coarse financial summary for private answer generation."""

from src.phase4.domain.ladder import assess_ladder
from src.phase4.profile.service import latest_snapshot


_STATUSES = {"سبز", "زرد", "قرمز"}


def load_chat_context(conn, owner):
    snapshot = latest_snapshot(conn, owner)
    attempt = conn.execute(
        """SELECT computed_result_json FROM coach_l1.assessment_attempts
           WHERE user_id = %s AND status = 'submitted'
           ORDER BY submitted_at DESC, version_id DESC LIMIT 1""", (owner,),
    ).fetchone()
    parts = []
    if snapshot and (status := snapshot["computed_metrics"].get("status")) in _STATUSES:
        parts.append(f"وضعیت کلی پروفایل مالی: {status}")
    if attempt and (status := attempt["computed_result_json"].get("status")) in _STATUSES:
        parts.append(f"سطح آخرین آزمون سلامت مالی: {status}")
    assessment = attempt["computed_result_json"] if attempt else None
    position = assess_ladder(snapshot, assessment)
    if position.current_title:
        parts.append(f"برآورد پلهٔ فعلی توانمندی مالی: {position.current_title}")
    if position.current_title or assessment and assessment.get("dimension_scores"):
        parts.append(f"اولویت آموزشی بعدی: {position.focus} ({position.topic})")
    return "؛ ".join(parts)


def load_context_for_owner(open_history_connection, owner):
    # The dispatcher calls this only after checking the committed permit against its binding.
    with open_history_connection("history") as conn, conn.transaction():
        conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        return load_chat_context(conn, owner)
