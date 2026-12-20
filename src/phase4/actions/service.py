"""Owner-scoped action plans and deterministic task suggestions."""

from unicodedata import category as unicode_category
from uuid import uuid4

from src.phase4.domain.ladder import LADDER, assess_ladder, stage_actions
from src.phase4.profile.service import latest_snapshot


_COLUMNS = "id, title, category, priority, source, is_completed, created_at, updated_at, completed_at"
_CATEGORIES = ("budget", "debt", "savings", "emergency", "planning")
_PRIORITIES = ("high", "medium", "low")
_GAP_TASKS = (
    ("installment_reduction_toman", "review-debt", "فهرست اقساط و زمان پرداخت آن‌ها را مرور کنید", "debt"),
    ("monthly_savings_shortfall_toman", "plan-savings", "یک هزینهٔ قابل کاهش برای افزایش پس‌انداز پیدا کنید", "savings"),
    ("emergency_fund_shortfall_toman", "build-reserve", "مبلغی منظم برای تکمیل صندوق اضطراری کنار بگذارید", "emergency"),
)


class ActionNotFound(Exception):
    """The task is unavailable to this owner."""


def list_actions(conn, owner):
    return conn.execute(
        f"""SELECT {_COLUMNS} FROM coach_l1.action_tasks
            WHERE user_id = %s ORDER BY created_at DESC, id DESC""", (owner,),
    ).fetchall()


def _insert(conn, owner, title, category, priority, source, key=None):
    return conn.execute(
        f"""INSERT INTO coach_l1.action_tasks
            (user_id, id, title, category, priority, source, suggestion_key)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, suggestion_key) DO NOTHING
            RETURNING {_COLUMNS}""",
        (owner, uuid4().hex, title, category, priority, source, key),
    ).fetchone()


def worksheet_action(conn, owner, title, key):
    return keyed_action(conn, owner, title, key, "planning", "medium", "manual")


def keyed_action(conn, owner, title, key, category, priority, source):
    row = _insert(conn, owner, title, category, priority, source, key)
    if row is not None:
        return row
    return conn.execute(
        f"SELECT {_COLUMNS} FROM coach_l1.action_tasks WHERE user_id=%s AND suggestion_key=%s",
        (owner, key),
    ).fetchone()


def _suggest(conn, owner):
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
    gaps = snapshot["computed_metrics"].get("gaps", {}) if snapshot else {}
    tasks = [(key, title, category, "high", "profile")
             for gap, key, title, category in _GAP_TASKS if gaps.get(gap, 0) > 0][:2]
    if attempt and attempt["computed_result_json"].get("status") in ("زرد", "قرمز"):
        tasks.append(("review-assessment", "دو پاسخ ضعیف‌تر آزمون را مرور و یک تغییر کوچک انتخاب کنید",
                      "planning", "high", "assessment"))
    source = "assessment" if attempt else "profile" if snapshot else "suggestion"
    position = assess_ladder(snapshot, attempt["computed_result_json"] if attempt else None)
    stage_tasks = [(task["id"], task["title"], task["category"], "medium", source)
                   for task in stage_actions(position)]
    tasks = stage_tasks[:1] + tasks[:2] + stage_tasks[1:]
    for key, title, category, priority, origin in tasks[:5]:
        _insert(conn, owner, title, category, priority, origin, key)
    return list_actions(conn, owner)


def create_actions(conn, owner, payload):
    if payload == {"generate": True} and type(payload["generate"]) is bool:
        return _suggest(conn, owner)
    if not isinstance(payload, dict) or set(payload) != {"title", "category", "priority", "source"}:
        raise ValueError("invalid action fields")
    title = payload["title"]
    if (not isinstance(title, str) or not 1 <= len(title.strip()) <= 160
            or any(unicode_category(char) in ("Cc", "Cs") for char in title)
            or payload["category"] not in _CATEGORIES or payload["priority"] not in _PRIORITIES
            or payload["source"] not in ("manual", "chat")):
        raise ValueError("invalid action")
    title = title.strip()
    category, priority, source = (payload[field] for field in ("category", "priority", "source"))
    key = None
    if source == "chat":
        key = next((task["id"] for stage in LADDER["stages"] for task in stage["actions"]
                    if task["title"] == title and task["category"] == category), None)
    row = _insert(conn, owner, title, category, priority, source, key)
    if row is None:
        row = conn.execute(
            f"""SELECT {_COLUMNS} FROM coach_l1.action_tasks
                WHERE user_id = %s AND suggestion_key = %s""", (owner, key),
        ).fetchone()
    return [row]


def set_completed(conn, owner, action_id, payload):
    if (not isinstance(payload, dict) or set(payload) != {"is_completed"}
            or type(payload["is_completed"]) is not bool):
        raise ValueError("invalid completion state")
    completed = payload["is_completed"]
    row = conn.execute(
        f"""UPDATE coach_l1.action_tasks
            SET is_completed = %s,
                completed_at = CASE WHEN %s THEN COALESCE(completed_at, statement_timestamp()) END,
                updated_at = CASE WHEN is_completed = %s THEN updated_at ELSE statement_timestamp() END
            WHERE user_id = %s AND id = %s
            RETURNING {_COLUMNS}""", (completed, completed, completed, owner, action_id),
    ).fetchone()
    if row is None:
        raise ActionNotFound()
    return row
