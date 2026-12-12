"""Review lifecycle and privacy using the real migration and history_app role."""

from contextlib import contextmanager
import json

import pytest

from src.phase4.admin.service import settings
from src.phase4.assessments.service import save_draft, submit_assessment
from src.phase4.profile.service import save_snapshot
from src.phase4.release.migrations import MIGRATION_DIR, MIGRATIONS, run_migrations
from src.phase4.reviews.sanitizer import safe_evidence, scrub_text
from test_slice10_assessment_packs import database  # noqa: F401


CONTACT = {"name": "نام خصوصی آزمایشی", "email": "private-review@example.test", "phone": "09123456789"}
NATIONAL_ID = "۰۰۱۲۳۴۵۶۷۸"
USER = "/v1/reviews"
SPECIALIST = "/v1/specialist/reviews"


def test_allowlisted_evidence_and_contact_patterns():
    assert safe_evidence({
        "monthly_income_toman": 17_000_000, "name": CONTACT["name"], "phone": CONTACT["phone"],
        "note": CONTACT, "answers": [{"question": 1, "value": "5"}, {"question": 2, "value": CONTACT["email"]}],
    }) == {"monthly_income_toman": 17_000_000, "answers": [{"question": 1, "value": "5"}]}
    assert scrub_text(f"{CONTACT['email']} / +۹۸ (۹۱۲) ۳۴۵-۶۷۸۹ / {NATIONAL_ID}") == (
        "[حذف‌شده] / [حذف‌شده] / [حذف‌شده]"
    )


def test_review_migration_privacy_rbac_and_lifecycle(database):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.errors import InsufficientPrivilege
    from psycopg.rows import dict_row

    from apps.api.product_session_api import build_admin_router
    from apps.api.routers.reviews import build_reviews_router

    result = run_migrations(database)
    assert result.applied == MIGRATIONS
    assert run_migrations(database).already_applied == MIGRATIONS
    raw_migration = (MIGRATION_DIR / "024_phase4_specialist_review.sql").read_text()
    database.execute(raw_migration)
    assert database.execute("""
        SELECT count(*) FROM coach_l1.system_settings WHERE key LIKE 'review_auto_%'
    """).fetchone() == (2,)

    database.execute("""
        INSERT INTO auth_l1.owners VALUES ('hr-reader'),('reviewer'),('another-reviewer');
        INSERT INTO coach_l1.organizations(name,slug) VALUES ('Test','review-test');
        INSERT INTO coach_l1.organization_members(org_id,user_id,role)
        SELECT o.id, entry.owner, entry.role FROM coach_l1.organizations o CROSS JOIN
          (VALUES ('administrator','admin'), ('reader','user'), ('other','member'),
                  ('hr-reader','hr_viewer'), ('reviewer','specialist'), ('another-reviewer','specialist'))
          AS entry(owner,role);
    """)

    @contextmanager
    def as_owner(owner):
        with database.transaction():
            database.execute("SET LOCAL ROLE history_app")
            database.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
            with database.cursor(row_factory=dict_row) as cursor:
                class Connection:
                    def execute(self, query, params=()):
                        return cursor.execute(query, params)

                yield Connection()

    def signed(request, raw, path, action, **kwargs):
        assert request.scope["raw_path"] == path
        actor = request.headers.get("x-test-owner", "reader")
        with as_owner(actor) as conn:
            return None, action({"conn": conn, "owner": actor})

    app = FastAPI()
    app.include_router(build_reviews_router(signed, (), None))
    app.include_router(build_admin_router(signed, (), None))

    def headers(owner):
        return {"x-test-owner": owner}

    profile = {"monthly_income": "10000000", "monthly_expenses": "5000000",
               "monthly_installments": "6000000", "emergency_fund": "3000000", "currency_input_unit": "toman"}
    with as_owner("reader") as conn:
        with pytest.raises(InsufficientPrivilege), database.transaction():
            conn.execute("SELECT contact_identity_json FROM coach_l1.specialist_review_requests")
        save_snapshot(conn, "reader", profile)
        draft = save_draft(conn, "reader", {
            "version_code": "memar_ladder_5-v1", "revision": 0,
            "answers": {"stage": "2", "_note": f"{CONTACT['name']} {CONTACT['email']} {CONTACT['phone']} {NATIONAL_ID}"},
        })
        submit_assessment(conn, "reader", {"version_code": "memar_ladder_5-v1", "revision": draft["revision"]})

    reviewer = headers("reviewer")
    with TestClient(app) as client:
        for actor in ("reader", "hr-reader"):
            assert client.get(SPECIALIST, headers=headers(actor)).status_code == 403
        assert client.get("/v1/admin/overview", headers=reviewer).status_code == 403
        assert client.get("/v1/admin/settings", headers=reviewer).status_code == 403
        assert client.get("/v1/coach-access", headers=reviewer).json()["specialist"] is True

        auto = client.get(SPECIALIST, headers=reviewer).json()["items"]
        assert {item["trigger_reason"] for item in auto} == {"narrative", "debt_ratio"}
        [high] = client.get(SPECIALIST, headers=reviewer, params={"status": "pending", "priority": "high"}).json()["items"]
        assert high["trigger_reason"] == "debt_ratio"
        narrative = next(item for item in auto if item["trigger_reason"] == "narrative")
        path = SPECIALIST + "/" + narrative["case_code"]
        grant_path = USER + "/" + narrative["case_code"] + "/consent"

        response = client.get(path, headers=reviewer)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert not response.json()["identity_consent_granted"]
        assert "contact_identity" not in response.json()
        assert response.json()["anonymized_payload_json"]["answers"] == [{"question": 1, "value": "2"}]
        assert response.json()["ai_draft_analysis"]["summary"]
        for secret in (*CONTACT.values(), NATIONAL_ID):
            assert secret not in response.text
        assert "user_id" not in response.json() and "source_id" not in response.json()
        assert client.post(grant_path, headers=headers("other"), json={"granted": True}).status_code == 404
        assert client.post(grant_path, json={"granted": False, "contact_identity": CONTACT}).status_code == 422
        assert client.post(grant_path, json={"granted": True, "contact_identity": CONTACT}).status_code == 200
        assert client.get(path, headers=reviewer).json()["contact_identity"] == CONTACT
        # The owner sees status, never internal contact projections or draft.
        assert "contact_identity" not in client.get(USER + "/my").json()["items"][0]

        manual = client.post(USER + "/request", json={"source_type": "manual_request"})
        assert manual.status_code == 201 and not manual.json()["identity_consent_granted"]
        assert client.get(SPECIALIST + "/" + manual.json()["case_code"], headers=reviewer).status_code == 200
        duplicate = client.post(USER + "/request", json={"source_type": "assessment", "source_id": "memar_ladder_5-v1"})
        assert duplicate.json()["case_code"] == narrative["case_code"]

        assert client.post(path + "/claim", headers=reviewer, json={}).json()["status"] == "in_review"
        assert client.post(path + "/claim", headers=headers("another-reviewer"), json={}).status_code == 409
        forbidden_edit = {"decision": "approved", "response": "پاسخ آزمایشی"}
        assert client.post(path + "/decision", headers=headers("another-reviewer"), json=forbidden_edit).status_code == 409
        clarification = client.post(path + "/decision", headers=reviewer, json={
            "decision": "needs_clarification", "response": "لطفاً پایداری درآمد را توضیح دهید.",
            "internal_note": "یادداشت داخلی آزمایشی",
        })
        assert clarification.json()["status"] == "needs_clarification"
        mine = json.dumps(client.get(USER + "/my").json(), ensure_ascii=False)
        assert "پایداری درآمد" in mine and "یادداشت داخلی آزمایشی" not in mine
        assert client.post(path + "/claim", headers=reviewer, json={}).status_code == 200

        assert client.post(grant_path, json={"granted": False}).status_code == 200
        approved = client.post(path + "/decision", headers=reviewer, json={
            "decision": "approved", "response": "پاسخ بازبینی شد. " + CONTACT["name"],
            "internal_note": "یادداشت دوم " + CONTACT["email"],
        })
        assert approved.status_code == 200 and approved.json()["status"] == "approved"
        again = client.get(path, headers=reviewer)
        assert "contact_identity" not in again.json()
        for secret in (*CONTACT.values(), NATIONAL_ID):
            assert secret not in again.text
        [final] = [row for row in client.get(USER + "/my").json()["items"] if row["case_code"] == narrative["case_code"]]
        assert final["verified_by_specialist"] is True and "پاسخ بازبینی شد" in final["final_specialist_response"]
        assert client.get(USER + "/my", headers=headers("other")).json() == {"items": []}

    with as_owner("administrator") as conn:
        settings(conn, {"review_auto_escalate_debt_ratio_pct": 75, "review_auto_escalate_narrative_assessments": False})
    database.execute(raw_migration)
    with as_owner("other") as conn:
        save_snapshot(conn, "other", profile)
    actions = database.execute("SELECT action FROM coach_l1.audit_logs").fetchall()
    assert [row[0] for row in actions].count("auto_referred") == 2
    assert {row[0] for row in actions} >= {
        "requested", "claimed", "approved", "needs_clarification", "consent_granted", "consent_revoked",
    }
    assert run_migrations(database).applied == ()
