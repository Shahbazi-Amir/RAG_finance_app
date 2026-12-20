"""Transactional migration and release verification for a Phase 3 baseline."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from src.phase4.domain.validator import load_configuration


MIGRATION_DIR = Path(__file__).resolve().parents[3] / "infra/postgres/migrations"
MIGRATIONS = (
    "018_financial_snapshots.up.sql",
    "019_assessments.up.sql",
    "020_action_tasks.up.sql",
    "021_admin_and_b2b_hr.up.sql",
    "022_domain_assessment.up.sql",
    "023_phase4_assessment_packs.sql",
    "024_phase4_specialist_review.sql",
    "025_phase4_memar_financial_engine.sql",
    "026_phase4_document_ingestion.sql",
    "027_phase4_learning.sql",
    "028_phase4_courses.sql",
    "029_phase4_financial_events.sql",
    "030_phase4_coach_turn_receipts.sql",
    "031_phase4_coach_history.sql",
    "032_phase4_coach_cancellations.sql",
    "033_phase4_chat_preferences.sql",
    "034_phase4_transaction_ledger.sql",
    "035_phase4_enrichment_and_qa_bank.sql",
    "036_phase4_consultation_audio_and_assessment_hub.sql",
    "037_phase4_plans_billing_and_support.sql",
    "038_phase4_metering_and_payment_provider.sql",
    "039_phase4_enrichment_index_sync.sql",
    "040_phase4_qualitative_profile_memory.sql",
    "041_phase4_coaching_roadmap_and_checkins.sql",
)
_POLICIES = {
    "coaching_roadmap_items": ("owner_only", "history_app", True),
    "coaching_checkins": ("owner_only", "history_app", True),
    "qualitative_profiles": ("owner_only", "history_app", True),
    "transaction_ledger": ("owner_only", "history_app", True),
    "chat_preferences": ("owner_only", "history_app", True),
    "coach_turn_cancellations": ("owner_only", "history_app", True),
    "coach_turn_receipts": ("owner_only", "history_app", True),
    "financial_events": ("owner_only", "history_app", True),
    "course_progress": ("owner_only", "history_app", True),
    "course_certificates": ("owner_only", "history_app", True),
    "lesson_progress": ("owner_only", "history_app", True),
    "learning_certificates": ("owner_only", "history_app", True),
    "financial_snapshots": ("owner_only", "history_app", True),
    "assessment_versions": ("visible_version", "history_app", False),
    "assessment_attempts": ("owner_only", "history_app", True),
    "action_tasks": ("owner_only", "history_app", True),
    "user_worksheets": ("owner_only", "history_app", True),
    "uploaded_documents": ("owner_only", "history_app", True),
    "extraction_drafts": ("owner_only", "history_app", True),
    "organizations": ("member_only", "history_app", False),
    "organization_members": ("owner_only", "history_app", False),
    "system_settings": ("coach_management", None, True),
}
_OUTER_TRANSACTION = re.compile(r"\s*BEGIN;\s*(.*?)\s*COMMIT;\s*", re.DOTALL)


class MigrationError(RuntimeError):
    """A safe, operator-facing migration or verification error."""


@dataclass(frozen=True)
class MigrationResult:
    applied: tuple[str, ...]
    already_applied: tuple[str, ...]
    assessment_version: str
    question_count: int


def _load_migration(directory, name):
    raw = (directory / name).read_bytes()
    statement = _OUTER_TRANSACTION.fullmatch(raw.decode("utf-8"))
    if not statement or not statement[1].strip():
        raise MigrationError(f"Unexpected transaction wrapper in {name}")
    return name, sha256(raw).hexdigest(), statement[1]


def _verify(conn, assessment):
    rows = conn.execute(
        """SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity, o.rolname,
                  p.policyname, p.roles, p.qual, p.with_check, p.cmd, p.permissive
           FROM pg_catalog.pg_class c
           JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
           JOIN pg_catalog.pg_roles o ON o.oid = c.relowner
           LEFT JOIN pg_catalog.pg_policies p
             ON p.schemaname = n.nspname AND p.tablename = c.relname
           WHERE n.nspname = 'coach_l1' AND c.relkind IN ('r','p')"""
    ).fetchall()
    for table, (policy, role, write_guard) in _POLICIES.items():
        matches = [row for row in rows if row[0] == table and row[4] == policy]
        if len(matches) != 1:
            raise MigrationError(f"Missing expected RLS policy on {table}")
        _, enabled, forced, owner, _, roles, using, check, command, permissive = matches[0]
        if (not enabled or not forced or set(roles) != {role or owner} or permissive != "PERMISSIVE"
                or command != ("ALL" if write_guard else "SELECT")
                or not using or (role and "app.owner_id" not in using)
                or (write_guard and (not check or role and "app.owner_id" not in check))):
            raise MigrationError(f"Invalid RLS policy on {table}")
    audit_policy = [row for row in rows if row[0] == "assessment_pack_audit" and row[4] == "assessment_audit_insert"]
    if (len(audit_policy) != 1 or audit_policy[0][1:3] != (True, True)
            or set(audit_policy[0][5]) != {"history_app"} or audit_policy[0][8] != "INSERT"
            or "app.owner_id" not in (audit_policy[0][7] or "")):
        raise MigrationError("Invalid assessment audit policy")
    for table in ("specialist_review_requests", "specialist_review_notes", "audit_logs"):
        policies = [row for row in rows if row[0] == table and row[4] == "specialist_review_management"]
        if (len(policies) != 1 or policies[0][1:3] != (True, True)
                or set(policies[0][5]) != {policies[0][3]}):
            raise MigrationError(f"Invalid specialist review RLS on {table}")
    for table in ("unanswered_questions_queue", "enrichment_drafts"):
        policies = [row for row in rows if row[0] == table and row[4] == "enrichment_management"]
        if (len(policies) != 1 or policies[0][1:3] != (True, True)
                or set(policies[0][5]) != {policies[0][3]}):
            raise MigrationError(f"Invalid enrichment RLS on {table}")
    for table in ("consultation_packages", "consultation_audio", "assessment_categories"):
        policies = [row for row in rows if row[0] == table and row[4] == "consultation_management"]
        if (len(policies) != 1 or policies[0][1:3] != (True, True)
                or set(policies[0][5]) != {policies[0][3]}):
            raise MigrationError(f"Invalid consultation RLS on {table}")
    for table in ("subscription_plans", "owner_subscriptions", "usage_meters", "usage_events",
                  "payment_orders", "support_tickets"):
        policies = [row for row in rows if row[0] == table and row[4] == "billing_management"]
        if (len(policies) != 1 or policies[0][1:3] != (True, True)
                or set(policies[0][5]) != {policies[0][3]}):
            raise MigrationError(f"Invalid billing RLS on {table}")
    app_role = conn.execute(
        "SELECT rolsuper, rolbypassrls FROM pg_catalog.pg_roles WHERE rolname = 'history_app'"
    ).fetchone()
    if app_role != (False, False):
        raise MigrationError("history_app must have neither superuser nor BYPASSRLS")

    # The migration owner verifies the catalog while holding an exclusive lock.
    # This transactional toggle is never visible to another session.
    conn.execute("ALTER TABLE coach_l1.assessment_versions NO FORCE ROW LEVEL SECURITY")
    baseline = conn.execute(
        """SELECT version_code, questions_json, scoring_rules_json
           FROM coach_l1.assessment_versions WHERE owner_id IS NULL AND version_code = %s
             AND pack_code = 'quick_15'""", (assessment["version_code"],),
    ).fetchone()
    catalog = conn.execute(
        """SELECT version_code, pack_code, renderer_type, status, is_active
           FROM coach_l1.assessment_versions WHERE owner_id IS NULL"""
    ).fetchall()
    conn.execute("ALTER TABLE coach_l1.assessment_versions FORCE ROW LEVEL SECURITY")
    expected = (assessment["version_code"], assessment["questions_json"], assessment["scoring_rules_json"])
    if (len(assessment["questions_json"]) != 15 or baseline != expected
            or any(active != (pack == "quick_15" and status == "published")
                   for _, pack, _, status, active in catalog if pack is not None)):
        raise MigrationError("Expected the configured published 15-question assessment")
    seeded = {row[:3] for row in catalog}
    packs = json.loads((Path(__file__).resolve().parents[1] / "domain/packs/memar.json").read_text())
    if not {(pack["version_code"], pack["pack_code"], pack["renderer_type"]) for pack in packs}.issubset(seeded):
        raise MigrationError("Missing official assessment pack versions")
    index = conn.execute(
        """SELECT i.indisunique, i.indisvalid, pg_get_expr(i.indpred, i.indrelid),
                  pg_get_indexdef(i.indexrelid, 1, true)
           FROM pg_index i WHERE i.indexrelid = to_regclass('coach_l1.assessment_one_published_per_pack')"""
    ).fetchone()
    if index != (True, True, "(status = 'published'::text)", "pack_code"):
        raise MigrationError("Missing unique published pack index")
    return expected[0], len(expected[1])


def run_migrations(conn, directory=MIGRATION_DIR):
    """Apply 018–041 exactly once per checksum, then verify within the same transaction."""
    patches = [_load_migration(Path(directory), name) for name in MIGRATIONS]
    _, _, assessment = load_configuration()
    applied, existing = [], []
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
        conn.execute("SET LOCAL search_path = pg_catalog")
        conn.execute("SELECT pg_catalog.pg_advisory_xact_lock(18022, 4)")
        baseline = conn.execute(
            """SELECT to_regclass('auth_l1.owners') IS NOT NULL AS auth_ready,
                      to_regclass('history_l1.folders') IS NOT NULL AS history_ready,
                      current_user <> 'history_app' AS migration_role"""
        ).fetchone()
        if baseline != (True, True, True):
            raise MigrationError("Requires Phase 3 through migration 017 and the migration owner")

        conn.execute("CREATE SCHEMA IF NOT EXISTS coach_release")
        conn.execute("REVOKE ALL ON SCHEMA coach_release FROM PUBLIC, history_app")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS coach_release.migrations (
                   name text PRIMARY KEY, sha256 text NOT NULL,
                   applied_at timestamptz NOT NULL DEFAULT clock_timestamp()
               )"""
        )
        conn.execute("REVOKE ALL ON coach_release.migrations FROM PUBLIC, history_app")
        recorded = dict(conn.execute("SELECT name, sha256 FROM coach_release.migrations").fetchall())
        if set(recorded) != set(MIGRATIONS[:len(recorded)]):
            raise MigrationError("Phase 4 migration ledger is not a prefix of this release")
        for name, checksum, sql in patches:
            if name in recorded:
                if recorded[name] != checksum:
                    raise MigrationError(f"Checksum mismatch: {name}")
                existing.append(name)
            else:
                conn.execute(sql)
                conn.execute("INSERT INTO coach_release.migrations (name, sha256) VALUES (%s, %s)",
                             (name, checksum))
                applied.append(name)
        version, questions = _verify(conn, assessment)
    return MigrationResult(tuple(applied), tuple(existing), version, questions)
