"""Published catalog and transactional administration of assessment packs."""

import json

from src.phase4.domain.pack_validator import validate_pack


_COLUMNS = """id, pack_code, version_code, title, description, renderer_type, status, is_primary,
              sort_order, source_reference, questions_json, scoring_config_json, published_at, created_by"""
_FIELDS = ("pack_code", "title", "description", "renderer_type", "is_primary", "sort_order",
           "source_reference", "questions_json", "scoring_config_json")
_CATALOG = "coach_l1.assessment_versions"


class PackNotFound(Exception):
    pass


class PackConflict(Exception):
    pass


class PackForbidden(Exception):
    pass


def public_questions(questions):
    return [{key: value for key, value in item.items() if key in {"id", "text", "group", "choices"}}
            for item in questions]


def published_packs(conn, owner):
    return conn.execute(
        """SELECT v.pack_code, v.title, v.description, v.renderer_type, v.is_primary,
                  jsonb_array_length(v.questions_json) AS question_count,
                  state.status AS completion_status, submitted.result AS latest_result,
                  submitted.submitted_at AS latest_submitted_at, submitted.version_code AS latest_version_code
           FROM coach_l1.assessment_versions v
           LEFT JOIN LATERAL (
               SELECT a.status FROM coach_l1.assessment_attempts a
               JOIN coach_l1.assessment_versions prior ON prior.id = a.version_id
               WHERE prior.pack_code = v.pack_code AND a.user_id = %s
                 AND (a.status <> 'draft' OR a.answers_json <> '{}'::jsonb)
               ORDER BY (a.version_id = v.id) DESC, a.updated_at DESC LIMIT 1
           ) state ON true
           LEFT JOIN LATERAL (
               SELECT a.computed_result_json AS result, a.submitted_at, prior.version_code
               FROM coach_l1.assessment_attempts a
               JOIN coach_l1.assessment_versions prior ON prior.id = a.version_id
               WHERE prior.pack_code = v.pack_code AND a.user_id = %s AND a.status = 'submitted'
               ORDER BY a.submitted_at DESC LIMIT 1
           ) submitted ON true
           WHERE v.status = 'published' AND v.owner_id IS NULL
           ORDER BY v.is_primary DESC, v.sort_order, v.pack_code""", (owner, owner),
    ).fetchall()


def pack_detail(conn, owner, code):
    version = conn.execute(
        f"""SELECT {_COLUMNS} FROM {_CATALOG}
            WHERE pack_code = %s AND status = 'published' AND owner_id IS NULL""", (code,),
    ).fetchone()
    if version is None:
        return None
    attempt = conn.execute(
        """SELECT a.status, a.revision, a.answers_json, a.updated_at, a.computed_result_json,
                  v.version_code, v.title, v.questions_json, v.renderer_type, v.pack_code
           FROM coach_l1.assessment_attempts a
           JOIN coach_l1.assessment_versions v ON v.id = a.version_id
           WHERE a.user_id = %s AND v.pack_code = %s
           ORDER BY (a.version_id = %s) DESC, a.updated_at DESC LIMIT 1""", (owner, code, version["id"]),
    ).fetchone()
    public = {key: value for key, value in version.items() if key not in {"created_by", "scoring_config_json"}}
    public["questions_json"] = public_questions(version["questions_json"])
    if attempt:
        attempt["questions_json"] = public_questions(attempt["questions_json"])
    current_result = (attempt["computed_result_json"]
                      if attempt and attempt["version_code"] == version["version_code"] else None)
    return {
        "assessment": {**public, "submitted_result": current_result},
        "draft": attempt if attempt and attempt["status"] == "draft" else None,
        "attempt": attempt if attempt and attempt["status"] == "submitted" else None,
    }


def _row(conn, version_id, *, lock=False):
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM {_CATALOG} WHERE id = %s AND owner_id IS NULL"
        + (" FOR UPDATE" if lock else ""), (version_id,),
    ).fetchone()
    if row is None:
        raise PackNotFound()
    return row


def _definition(payload):
    validate_pack(payload)
    normal = {"description": "", "is_primary": False, "sort_order": 100,
              "source_reference": {}, "scoring_config_json": {}, **payload}
    return {field: normal[field] for field in _FIELDS}


def _values(pack):
    return tuple(json.dumps(pack[field], ensure_ascii=False, allow_nan=False) if isinstance(pack[field], (dict, list))
                 else pack[field] for field in _FIELDS)


def manage_pack(conn, owner, action, version_id=None, payload=None):
    if not conn.execute("SELECT coach_l1.is_coach_admin() AS allowed").fetchone()["allowed"]:
        raise PackForbidden()
    if action in ("publish", "archive", "update"):
        current = _row(conn, version_id)
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 23))", (current["pack_code"],))
        current = _row(conn, version_id, lock=True)
    if action == "list":
        result = {"items": conn.execute(
            f"""SELECT {_COLUMNS} FROM {_CATALOG} WHERE owner_id IS NULL
                ORDER BY sort_order, pack_code, id DESC"""
        ).fetchall()}
    elif action in ("create", "import"):
        if not isinstance(payload, dict):
            raise ValueError("ساختار بسته باید یک شیء JSON باشد.")
        if action == "create" and "from_version_id" in payload:
            source_id = payload["from_version_id"]
            if type(source_id) is not int or not 1 <= source_id < 2**63:
                raise ValueError("شناسهٔ نسخهٔ مبدأ معتبر نیست.")
            payload = {**_row(conn, source_id), **payload}
        pack = _definition(payload)
        # Keep server-owned identities and lifecycle fields out of imported data.
        pack_code = pack["pack_code"]
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 23))", (pack_code,))
        number = conn.execute(
            f"""SELECT COALESCE(MAX((substring(version_code FROM '-v([0-9]+)$'))::int), 0) + 1 AS next
                FROM {_CATALOG} WHERE pack_code = %s""", (pack_code,),
        ).fetchone()["next"]
        code = f"{pack_code}-v{number}"
        result = conn.execute(
            f"""INSERT INTO {_CATALOG} ({', '.join(_FIELDS)},
                        version_code, status, scoring_rules_json, created_by)
                VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,'draft','{{}}',%s)
                RETURNING {_COLUMNS}""", (*_values(pack), code, owner),
        ).fetchone()
        version_id = result["id"]
    elif action == "update":
        if current["status"] != "draft":
            raise PackConflict("برای ویرایش، ابتدا یک نسخهٔ پیش‌نویس بسازید.")
        if not isinstance(payload, dict) or set(payload) - set(_FIELDS) or payload.get(
            "pack_code", current["pack_code"]
        ) != current["pack_code"]:
            raise ValueError("فیلدهای ویرایش معتبر نیستند. شناسهٔ بسته در این نسخه ثابت است.")
        pack = _definition({**current, **payload})
        result = conn.execute(
            f"""UPDATE {_CATALOG} SET title=%s, description=%s, renderer_type=%s, is_primary=%s,
                     sort_order=%s, source_reference=%s::jsonb, questions_json=%s::jsonb,
                     scoring_config_json=%s::jsonb
                WHERE id=%s RETURNING {_COLUMNS}""", (*_values(pack)[1:], version_id),
        ).fetchone()
    elif action == "validate":
        try:
            validate_pack(_row(conn, version_id), publishing=True)
            result = {"valid": True, "errors": []}
        except ValueError as exc:
            result = {"valid": False, "errors": [str(exc)]}
    elif action == "export":
        row = _row(conn, version_id)
        result = {field: row[field] for field in _FIELDS}
    elif action == "publish":
        if current["status"] != "draft":
            raise PackConflict("فقط نسخهٔ پیش‌نویس قابل انتشار است.")
        validate_pack(current, publishing=True)
        conn.execute(
            f"UPDATE {_CATALOG} SET status='archived', is_active=false WHERE pack_code=%s AND status='published'",
            (current["pack_code"],),
        )
        result = conn.execute(
            f"""UPDATE {_CATALOG} SET status='published', published_at=clock_timestamp(),
                        is_active=(pack_code='quick_15') WHERE id=%s RETURNING {_COLUMNS}""", (version_id,),
        ).fetchone()
    elif action == "archive":
        result = conn.execute(
            f"UPDATE {_CATALOG} SET status='archived', is_active=false WHERE id=%s RETURNING {_COLUMNS}",
            (version_id,),
        ).fetchone()
    else:
        raise ValueError("عملیات بسته معتبر نیست.")
    conn.execute(
        "INSERT INTO coach_l1.assessment_pack_audit (owner_id, version_id, action) VALUES (%s,%s,%s)",
        (owner, version_id, action),
    )
    return result
