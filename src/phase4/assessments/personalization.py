"""Owner-controlled preferences and catalog-backed educational recommendations."""

from src.phase4.assessments.courses import CATALOG
from src.phase4.assessments.learning import _PASS, _progress, recommendation


_DEFAULT = {"answer_style": "standard", "profile_enabled": True, "documents_enabled": False}
_STYLE = {
    "standard": "",
    "concise": "پاسخ را کوتاه بنویس و فقط نکته‌های لازم و مستند را نگه دار.",
    "step_by_step": "اگر درخواست عملی است، گام‌های دارای شاهد را به ترتیب و کوتاه توضیح بده.",
}
_FIELDS = "answer_style, profile_enabled, documents_enabled"


def preferences(conn, owner):
    return conn.execute(
        f"SELECT {_FIELDS} FROM coach_l1.chat_preferences WHERE owner_id=%s", (owner,),
    ).fetchone() or dict(_DEFAULT)


def save_preferences(conn, owner, body):
    if (not isinstance(body, dict) or body.keys() != _DEFAULT.keys()
            or body["answer_style"] not in tuple(_STYLE)
            or any(type(body[key]) is not bool for key in ("profile_enabled", "documents_enabled"))):
        raise ValueError("ترجیحات گفت‌وگو معتبر نیست.")
    return conn.execute(
        f"""INSERT INTO coach_l1.chat_preferences (owner_id, {_FIELDS})
            VALUES (%s,%s,%s,%s)
            ON CONFLICT (owner_id) DO UPDATE SET
                answer_style=EXCLUDED.answer_style, profile_enabled=EXCLUDED.profile_enabled,
                documents_enabled=EXCLUDED.documents_enabled
            RETURNING {_FIELDS}""",
        (owner, *(body[key] for key in _DEFAULT)),
    ).fetchone()


def style_instruction(style):
    return _STYLE.get(style, "")


def educational_path(conn, owner, snapshot, funds, assessment, *, preferred=()):
    completed = {code for code, score in _progress(conn, owner).items() if score >= _PASS}
    rows = conn.execute(
        """SELECT item_code FROM coach_l1.course_progress
           WHERE owner_id=%s AND course_code='financial' AND item_code LIKE 'lesson-%%'""", (owner,),
    ).fetchall()
    completed.update(row["item_code"].removeprefix("lesson-") for row in rows)
    selection = recommendation(snapshot, funds, assessment, completed, preferred=preferred)
    _, _, chapters = CATALOG["financial"]
    lessons = [(chapter, lesson) for chapter, _, entries, _ in chapters for lesson in entries]
    preferred = selection["code"] if selection else None
    available = [(chapter, lesson) for chapter, lesson in lessons if lesson[0] not in completed]
    match = next(((chapter, lesson) for chapter, lesson in available if lesson[0] == preferred), None)
    if match is None and available:
        match = available[0]
    if match is None:
        return None
    chapter, (code, title, _, example, _) = match
    return {"course": "financial", "chapter": chapter, "lesson": code, "title": title, "exercise": example,
            "reason": selection["reason"] if code == preferred else "درس بعدی در مسیر آموزش"}
