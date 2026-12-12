"""Owner-scoped drafts and atomic submission for published assessments."""

import json

from src.phase4.assessments.packs import pack_detail, public_questions
from src.phase4.calculators.assessment import score_assessment
from src.phase4.calculators.pack_scoring import score_pack
from src.phase4.profile.service import latest_snapshot


_ATTEMPT_COLUMNS = "status, revision, answers_json, computed_result_json, updated_at, submitted_at"


class AssessmentConflict(Exception):
    """The version, draft revision, or attempt status prevents the operation."""


def active_assessment(conn, owner, pack_code=None):
    if pack_code is not None:
        detail = pack_detail(conn, owner, pack_code)
        return detail["assessment"] if detail else None
    return conn.execute(
        """SELECT version_code, title, questions_json, created_at,
                  (SELECT a.computed_result_json FROM coach_l1.assessment_attempts a
                   WHERE a.user_id = %s AND a.version_id = v.id AND a.status = 'submitted')
                      AS submitted_result
           FROM coach_l1.assessment_versions v
           WHERE is_active AND owner_id IS NULL""", (owner,),
    ).fetchone()


def latest_draft(conn, owner, pack_code=None):
    if pack_code is not None:
        draft = conn.execute(
            """SELECT v.version_code, v.title, v.questions_json, v.renderer_type, v.pack_code,
                      a.status, a.revision, a.answers_json, a.updated_at
               FROM coach_l1.assessment_attempts a
               JOIN coach_l1.assessment_versions v ON v.id = a.version_id
               WHERE a.user_id = %s AND a.status = 'draft' AND v.pack_code = %s
               ORDER BY a.updated_at DESC, a.version_id DESC LIMIT 1""", (owner, pack_code),
        ).fetchone()
        if draft:
            draft["questions_json"] = public_questions(draft["questions_json"])
        return draft
    return conn.execute(
        """SELECT v.version_code, v.title, v.questions_json, a.status, a.revision, a.answers_json, a.updated_at
           FROM coach_l1.assessment_attempts a
           JOIN coach_l1.assessment_versions v ON v.id = a.version_id
           WHERE a.user_id = %s AND a.status = 'draft'
             AND COALESCE(to_jsonb(v)->>'pack_code', 'quick_15') = 'quick_15'
           ORDER BY a.updated_at DESC, a.version_id DESC LIMIT 1""", (owner,),
    ).fetchone()


def _version_request(conn, payload, *, with_answers):
    fields = {"version_code", "revision", "answers"} if with_answers else {"version_code", "revision"}
    if not isinstance(payload, dict) or payload.keys() - {"pack_code"} != fields:
        raise ValueError("invalid assessment payload")
    code, revision = payload["version_code"], payload["revision"]
    if (not isinstance(code, str) or not code.isascii() or not 1 <= len(code) <= 64
            or type(revision) is not int or not 0 <= revision < 2**63 - 1):
        raise ValueError("invalid version or revision")
    version = conn.execute(
        """SELECT id, version_code, questions_json, scoring_rules_json, is_active, to_jsonb(v) AS definition
           FROM coach_l1.assessment_versions v WHERE version_code = %s""", (code,),
    ).fetchone()
    if version is None or (
        "pack_code" in payload and version.get("definition", {}).get("pack_code") != payload["pack_code"]
    ):
        raise AssessmentConflict()
    return version, revision


def save_draft(conn, owner, payload):
    version, revision = _version_request(conn, payload, with_answers=True)
    answers = payload["answers"]
    definition = version.get("definition", {})
    renderer = definition.get("renderer_type")
    choices = {question["id"]: question.get("choices", {}) for question in version["questions_json"]}
    if renderer == "radar_6":
        choices = dict.fromkeys(choices, {str(value) for value in range(0, 101, 5)})
    if renderer == "ladder_5" and isinstance(answers, dict) and "_note" in answers:
        note = answers["_note"]
        if not isinstance(note, str) or len(note) > 500 or "\x00" in note:
            raise ValueError("یادداشت باید حداکثر ۵۰۰ نویسه باشد.")
        choices["_note"] = {note}
    if not isinstance(answers, dict) or any(
        key not in choices or not isinstance(value, str) or value not in choices[key]
        for key, value in answers.items()
    ):
        raise ValueError("invalid assessment answers")
    params = (json.dumps(answers), owner, version["id"])
    if revision == 0:
        pack_code = definition.get("pack_code")
        published = version["is_active"]
        if pack_code is not None:
            conn.execute("SELECT pg_advisory_xact_lock_shared(hashtextextended(%s, 23))", (pack_code,))
            current = conn.execute(
                "SELECT status FROM coach_l1.assessment_versions WHERE id = %s", (version["id"],),
            ).fetchone()
            published = current is not None and current["status"] == "published"
        if not published:
            raise AssessmentConflict()
        row = conn.execute(
            f"""INSERT INTO coach_l1.assessment_attempts (answers_json, user_id, version_id)
                VALUES (%s::jsonb, %s, %s) ON CONFLICT (user_id, version_id) DO NOTHING
                RETURNING {_ATTEMPT_COLUMNS}""", params,
        ).fetchone()
    else:
        row = conn.execute(
            f"""UPDATE coach_l1.assessment_attempts
                SET answers_json = %s::jsonb, revision = revision + 1, updated_at = clock_timestamp()
                WHERE user_id = %s AND version_id = %s AND status = 'draft' AND revision = %s
                RETURNING {_ATTEMPT_COLUMNS}""", (*params, revision),
        ).fetchone()
    if row is None:
        raise AssessmentConflict()
    return {"version_code": version["version_code"], **row}


def submit_assessment(conn, owner, payload):
    version, revision = _version_request(conn, payload, with_answers=False)
    identity = (owner, version["id"])
    row = conn.execute(
        f"""SELECT {_ATTEMPT_COLUMNS} FROM coach_l1.assessment_attempts
            WHERE user_id = %s AND version_id = %s FOR UPDATE""", identity,
    ).fetchone()
    if row is None or row["revision"] != revision:
        raise AssessmentConflict()
    if row["status"] == "draft":
        definition = version.get("definition", {})
        if version["scoring_rules_json"]:
            result = score_assessment(row["answers_json"], version["scoring_rules_json"])
        else:
            snapshot = latest_snapshot(conn, owner) if definition["renderer_type"] == "ladder_5" else None
            result = score_pack(definition, row["answers_json"], snapshot)
        row = conn.execute(
            f"""UPDATE coach_l1.assessment_attempts
                SET status = 'submitted', computed_result_json = %s::jsonb,
                    updated_at = statement_timestamp(), submitted_at = statement_timestamp()
                WHERE user_id = %s AND version_id = %s
                RETURNING {_ATTEMPT_COLUMNS}""", (json.dumps(result, ensure_ascii=False), *identity),
        ).fetchone()
    return {"version_code": version["version_code"], **row}
