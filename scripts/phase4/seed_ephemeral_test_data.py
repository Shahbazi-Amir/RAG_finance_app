"""Install synthetic fixtures in the explicitly marked ip_test product database."""

import argparse
import json
import os
import subprocess
import sys

from src.phase4.calculators.assessment import score_assessment
from src.phase4.calculators.health import calc_financial_health
from src.phase4.domain.validator import load_configuration


ACTORS = ("admin", "hr", "member-1", "member-2", "member-3", "member-4", "member-5")
MEMBERS = tuple(actor for actor in ACTORS if actor.startswith("member-"))
ACTORS = (*ACTORS, "specialist")
OWNERS = {actor: "phase4-preview-" + actor for actor in ACTORS}
ORG_HIGH, ORG_LOW = "phase4-preview-high", "phase4-preview-low"
_PROFILES = (
    (10_000_000, 8_000_000, 4_000_000, 0),
    (20_000_000, 10_000_000, 4_000_000, 0),
    (22_000_000, 14_000_000, 7_000_000, 10_000_000),
    (28_000_000, 14_000_000, 3_000_000, 52_000_000),
    (40_000_000, 16_000_000, 4_000_000, 90_000_000),
)


def _literal(value):
    return "'" + value.replace("'", "''") + "'"


def _json(value):
    return _literal(json.dumps(value, ensure_ascii=False)) + "::jsonb"


def seed_sql(mode=None):
    if (os.getenv("DEPLOY_MODE") if mode is None else mode) != "ip_test":
        raise ValueError("Synthetic seed is restricted to ip_test.")
    _, _, quiz = load_configuration()
    code = _literal(quiz["version_code"])
    rules = quiz["scoring_rules_json"]
    statements = [f"""BEGIN;
SET LOCAL standard_conforming_strings = on;
SELECT pg_advisory_xact_lock(18022, 9);
DO $$
BEGIN
    IF to_regclass('coach_release.ephemeral_target') IS NULL THEN
        RAISE EXCEPTION 'EPHEMERAL_DATABASE_REQUIRED';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM coach_l1.assessment_versions
                   WHERE owner_id IS NULL AND is_active AND version_code = {code}
                     AND jsonb_array_length(questions_json) = 15) THEN
        RAISE EXCEPTION 'PUBLISHED_PREVIEW_ASSESSMENT_REQUIRED';
    END IF;
END;
$$;"""]
    for actor, owner in OWNERS.items():
        statements.append(f"INSERT INTO auth_l1.owners(owner_id) VALUES ({_literal(owner)}) ON CONFLICT DO NOTHING;")
    statements.append(f"""INSERT INTO coach_l1.organizations(name, slug)
        VALUES ('سازمان آزمون گزارش', '{ORG_HIGH}'), ('سازمان آزمون حد نصاب', '{ORG_LOW}')
        ON CONFLICT (slug) DO NOTHING;""")
    for actor, owner in OWNERS.items():
        if actor == "specialist":
            continue  # Isolated specialist organization is provisioned below.
        role = {"admin": "admin", "hr": "hr_viewer"}.get(actor, "member")
        slugs = (ORG_HIGH, ORG_LOW) if actor == "hr" else (ORG_HIGH,)
        for slug in slugs:
            statements.append(f"""INSERT INTO coach_l1.organization_members(org_id,user_id,role)
              SELECT id, {_literal(owner)}, {_literal(role)} FROM coach_l1.organizations WHERE slug={_literal(slug)}
              ON CONFLICT DO NOTHING;""")
    statements.append("""INSERT INTO auth_l1.owners(owner_id)
        VALUES ('phase4-preview-specialist') ON CONFLICT DO NOTHING;
        INSERT INTO coach_l1.organizations(name,slug)
        VALUES ('سازمان آزمون کارتابل','preview-specialist') ON CONFLICT (slug) DO NOTHING;
        INSERT INTO coach_l1.organization_members(org_id,user_id,role)
        SELECT id,'phase4-preview-specialist','specialist' FROM coach_l1.organizations WHERE slug='preview-specialist'
        ON CONFLICT DO NOTHING;""")
    for number, (owner, values) in enumerate(zip(tuple(OWNERS[actor] for actor in MEMBERS), _PROFILES, strict=True)):
        who = _literal(owner)
        metrics = calc_financial_health(*values)
        choose = min if number < 2 else max
        answers = {ident: choose(points, key=points.get) for ident, points in rules["choice_points"].items()}
        result = score_assessment(answers, rules)
        statements.append(
            f"""INSERT INTO coach_l1.financial_snapshots
                    (owner_id,monthly_income_toman,monthly_expenses_toman,monthly_installments_toman,
                     emergency_fund_toman,currency_input_unit,formula_version,computed_metrics)
                SELECT {who}, {', '.join(map(str, values))}, 'toman', {_literal(metrics['formula_version'])}, {_json(metrics)}
                WHERE NOT EXISTS (SELECT 1 FROM coach_l1.financial_snapshots WHERE owner_id={who});""")
        if owner == OWNERS["member-1"]:
            # The old seed used a distinct updated_at; real submissions set it to submitted_at.
            statements.append(f"""DELETE FROM coach_l1.assessment_attempts a
                USING coach_l1.assessment_versions v
                WHERE a.version_id=v.id AND v.owner_id IS NULL AND v.version_code={code}
                  AND a.user_id={who} AND a.status='submitted' AND a.revision=1
                  AND a.updated_at<>a.submitted_at AND a.answers_json={_json(answers)}
                  AND a.computed_result_json={_json(result)};""")
            continue
        statements.append(f"""INSERT INTO coach_l1.assessment_attempts
                    (user_id,version_id,status,answers_json,computed_result_json,submitted_at)
                SELECT {who},id,'submitted',{_json(answers)},{_json(result)},statement_timestamp()
                FROM coach_l1.assessment_versions WHERE owner_id IS NULL AND version_code={code}
                ON CONFLICT DO NOTHING;""")
    return "\n".join([*statements, "COMMIT;"]) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--emit-sql", action="store_true")
    args = parser.parse_args()
    try:
        sql = seed_sql()
        if args.emit_sql:
            sys.stdout.write(sql)
        else:
            subprocess.run(["psql", "-X", "-v", "ON_ERROR_STOP=1", "-d", "phase4_ephemeral"],
                           input=sql, text=True, stdout=subprocess.DEVNULL, check=True)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print("Seed rejected or failed; requires a marked ip_test database.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
