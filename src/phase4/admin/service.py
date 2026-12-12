"""Administrative operations through the owner-bound database entry points."""

import json
import re

from src.phase4.calculators.memar_engine import DEFAULTS, MONTHS, validate_rules


class AccessDenied(Exception):
    """The authenticated owner lacks the required scope."""


class MemberNotFound(Exception):
    """The requested membership does not exist."""


USER_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
ORG_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_ROLES = ("member", "user", "hr_viewer", "specialist", "admin")
_SOURCE_STATUS = ("unconfigured", "ready", "maintenance", "disabled")


def _authorized_result(conn, query, parameters=()):
    result = conn.execute(query, parameters).fetchone()["result"]
    if result is None:
        raise AccessDenied()
    return result


def read_access(conn):
    return _authorized_result(conn, "SELECT coach_l1.coach_access() AS result")


def overview(conn):
    return _authorized_result(conn, "SELECT coach_l1.coach_admin_overview() AS result")


def users(conn, cursor):
    return _authorized_result(conn, "SELECT coach_l1.coach_admin_users(%s) AS result", (cursor,))


def update_user(conn, user_id, payload):
    if (not isinstance(payload, dict) or payload.keys() - {"org_slug", "role", "is_active"}
            or not payload.keys() & {"role", "is_active"}):
        raise ValueError("invalid membership fields")
    org, role, active = payload.get("org_slug"), payload.get("role"), payload.get("is_active")
    if ("org_slug" in payload and (not isinstance(org, str) or not ORG_SLUG.fullmatch(org))
            or "role" in payload and role not in _ROLES
            or "is_active" in payload and type(active) is not bool):
        raise ValueError("invalid membership values")
    result = _authorized_result(
        conn, "SELECT coach_l1.coach_update_member(%s, %s, %s, %s) AS result",
        (user_id, org, role, active),
    )
    if not result:
        raise MemberNotFound()
    return result


def settings(conn, payload=None):
    if payload is not None:
        if not isinstance(payload, dict) or not payload or payload.keys() - {
            "threshold_version", "knowledge_sources", "review_auto_escalate_debt_ratio_pct",
            "review_auto_escalate_narrative_assessments", "upload_max_size_mb", "vision_extraction_enabled", *DEFAULTS,
        }:
            raise ValueError("invalid settings fields")
        if "upload_max_size_mb" in payload:
            max_size = payload["upload_max_size_mb"]
            if type(max_size) is not int or not 1 <= max_size <= 10:
                raise ValueError("invalid upload size limit")
        if "vision_extraction_enabled" in payload and type(payload["vision_extraction_enabled"]) is not bool:
            raise ValueError("invalid vision extraction setting")
        financial_rules = {key: payload[key] for key in DEFAULTS.keys() & payload.keys()}
        if financial_rules:
            validate_rules(financial_rules)
            if set(MONTHS) & financial_rules.keys():
                conn.execute("SELECT pg_advisory_xact_lock(25,1)")
                current = _authorized_result(conn, "SELECT coach_l1.coach_admin_settings(NULL) AS result")
                validate_rules({**DEFAULTS, **{key: current[key] for key in DEFAULTS.keys() & current.keys()},
                                **financial_rules}, complete=True)
        if "review_auto_escalate_debt_ratio_pct" in payload:
            threshold = payload["review_auto_escalate_debt_ratio_pct"]
            if type(threshold) is not int or not 0 <= threshold <= 100:
                raise ValueError("invalid review threshold")
        if "review_auto_escalate_narrative_assessments" in payload and type(
            payload["review_auto_escalate_narrative_assessments"]
        ) is not bool:
            raise ValueError("invalid narrative referral setting")
        if "threshold_version" in payload:
            version = payload["threshold_version"]
            if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", version):
                raise ValueError("invalid threshold version")
        if "knowledge_sources" in payload:
            source = payload["knowledge_sources"]
            if (not isinstance(source, dict) or source.keys() != {"status", "label"}
                    or source["status"] not in _SOURCE_STATUS or not isinstance(source["label"], str)
                    or not 1 <= len(source["label"].strip()) <= 120 or not source["label"].isprintable()):
                raise ValueError("invalid knowledge sources")
    return _authorized_result(
        conn, "SELECT coach_l1.coach_admin_settings(%s::jsonb) AS result",
        (json.dumps(payload, ensure_ascii=False) if payload is not None else None,),
    )


def hr_report(conn, org):
    return _authorized_result(conn, "SELECT coach_l1.coach_hr_report(%s) AS result", (org,))
