"""Regression coverage for the official assessment catalog and version lifecycle."""

from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import pytest

from src.phase4.calculators.pack_scoring import score_pack
from src.phase4.domain.pack_validator import validate_pack
from src.phase4.release.migrations import MIGRATION_DIR, MIGRATIONS, run_migrations


ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "src/phase4/domain/packs/memar.json"
PACKS = {item["pack_code"]: item for item in json.loads(SEED.read_text())}
ADMIN = "/v1/admin/assessment-packs"
PUBLIC = "/v1/assessments"


def test_seed_matches_sql_and_validates():
    sql_seed = (MIGRATION_DIR / "023_phase4_assessment_packs.sql").read_text().split("$packs$")[1]
    assert json.loads(sql_seed) == list(PACKS.values())
    for pack in PACKS.values():
        validate_pack(pack, publishing=pack["status"] == "published")
    with pytest.raises(ValueError):
        validate_pack(PACKS["memar_risk_allocation"], publishing=True)


@pytest.mark.parametrize("min_score", [22, 24])
def test_allocation_rejects_overlap_and_gaps(min_score):
    pack = deepcopy(PACKS["memar_risk_allocation"])
    pack["scoring_config_json"]["bands"][1]["min"] = min_score
    with pytest.raises(ValueError, match="پیوسته"):
        validate_pack(pack)


def test_allocation_scoring_requires_full_coverage():
    pack = deepcopy(PACKS["memar_risk_allocation"])
    pack["questions_json"] = [
        {"id": "1", "text": "سطح ریسک را انتخاب کنید", "choices": {"a": "پایین", "b": "بالا"},
         "points": {"a": 7, "b": 75}},
    ]
    pack["scoring_config_json"]["question_count"] = 1
    validate_pack(pack, publishing=True)
    assert score_pack(pack, {"1": "a"})["allocation"]["fixed_income"] == 100
    assert score_pack(pack, {"1": "b"})["allocation"]["equity"] == 100
    pack["scoring_config_json"]["bands"].pop()
    with pytest.raises(ValueError, match="دامنه"):
        validate_pack(pack, publishing=True)


@pytest.mark.parametrize("invalid", [
    {"text": "placeholder"}, {"text": "   "}, {"id": "2"}, {"choices": {"1": "موافق"}},
])
def test_rejects_invalid_wheel_question(invalid):
    pack = deepcopy(PACKS["memar_wheel_24"])
    pack["questions_json"][0].update(invalid)
    with pytest.raises(ValueError):
        validate_pack(pack)


def test_published_pack_scoring_without_database():
    wheel = score_pack(PACKS["memar_wheel_24"], {
        str(i): "5" if i <= 4 else "1" if 5 <= i <= 8 else "3" for i in range(1, 25)
    })
    assert len(wheel["axes"]) == 24
    assert [domain["score"] for domain in wheel["domains"]] == [5, 1, 3, 3, 3, 3]
    assert wheel["strongest"] == ["خرج و پس‌انداز"]
    assert wheel["weakest"] == ["اعتبار و بدهی"]
    check_ladder = score_pack(PACKS["memar_ladder_5"], {"stage": "5", "_note": "پاسخ خصوصی"})
    assert check_ladder["selected_title"] == "رفاه مالی" and check_ladder["system_stage"] is None
    assert "_note" not in check_ladder
    job = score_pack(PACKS["memar_job_satisfaction_6"], {str(i): str(20 * (i - 1)) for i in range(1, 7)})
    assert [axis["score"] for axis in job["axes"]] == [0, 20, 40, 60, 80, 100]


def test_pack_query_routes_leave_legacy_dispatch_unchanged(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from apps.api.routers import assessment_packs

    seen = []

    def signed(request, raw, path, action):
        assert request.scope["raw_path"] == path
        seen.append((path, raw))
        return None, action({"conn": None, "owner": "reader"})

    def active(conn, owner, code):
        assert owner == "reader"
        return {"pack_code": code}

    monkeypatch.setattr(assessment_packs, "active_assessment", active)
    app = FastAPI()
    app.include_router(assessment_packs.build_assessment_packs_router(signed, (), None))

    @app.get(PUBLIC + "/active")
    def legacy():
        return {"legacy": True}

    with TestClient(app) as client:
        assert client.get(PUBLIC + "/active").json() == {"legacy": True}
        assert not seen
        response = client.get(PUBLIC + "/active", params={"pack_code": "memar_wheel_24"})
        assert response.json() == {"assessment": {"pack_code": "memar_wheel_24"}}
        assert seen == [(b"/v1/assessments/active", b"")]
        assert client.get(PUBLIC + "/active?pack_code=a&pack_code=b").status_code == 422


@pytest.fixture(scope="module")
def database():
    psycopg = pytest.importorskip("psycopg")
    bindir = os.getenv("PHASE4_PG_BIN")
    initdb = str(Path(bindir) / "initdb") if bindir else shutil.which("initdb")
    pg_ctl = str(Path(bindir) / "pg_ctl") if bindir else shutil.which("pg_ctl")
    if not initdb or not pg_ctl or os.geteuid() == 0:
        pytest.skip("Temporary PostgreSQL requires initdb/pg_ctl and a non-root user")
    with TemporaryDirectory(prefix="p4pg-", dir="/tmp") as directory:
        data = str(Path(directory) / "db")
        subprocess.run(
            [initdb, "-D", data, "-U", "pack_test_owner", "-A", "trust", "--no-locale", "-E", "UTF8"],
            check=True, capture_output=True,
        )
        subprocess.run(
            [pg_ctl, "-D", data, "-l", str(Path(directory) / "postgres.log"),
             "-o", f"-k {directory} -c listen_addresses=''", "-w", "start"],
            check=True, capture_output=True,
        )
        try:
            with psycopg.connect(host=directory, dbname="postgres", user="pack_test_owner", autocommit=True) as conn:
                # Install the real History tables needed by the linked coach receipt.
                conn.execute("""
                    CREATE ROLE history_app;
                    CREATE SCHEMA auth_l1;
                    CREATE TABLE auth_l1.owners (owner_id text PRIMARY KEY);
                    INSERT INTO auth_l1.owners VALUES ('administrator'), ('reader'), ('other');
                """)
                for migration in ("001_history_l1.up.sql", "002_one_attempt.up.sql",
                                  "015_conversation_soft_delete.up.sql", "016_conversation_sidebar.up.sql",
                                  "017_conversation_folders.up.sql"):
                    conn.execute((MIGRATION_DIR / migration).read_text())
                yield conn
        finally:
            subprocess.run([pg_ctl, "-D", data, "-m", "fast", "-w", "stop"], check=True, capture_output=True)


def test_postgres_migrations_and_http_lifecycle(database):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row

    from apps.api.routers.assessment_packs import build_assessment_packs_router
    from src.phase4.assessments.service import active_assessment
    from src.phase4.profile.service import save_snapshot

    first = run_migrations(database)
    second = run_migrations(database)
    assert first.applied == second.already_applied == MIGRATIONS
    assert not first.already_applied and not second.applied
    assert first.question_count == 15
    raw_migration = (MIGRATION_DIR / "023_phase4_assessment_packs.sql").read_text()
    database.execute(raw_migration)
    assert database.execute(
        "SELECT count(*) FROM coach_l1.assessment_versions WHERE status = 'published'"
    ).fetchone() == (4,)
    database.execute("""
        INSERT INTO coach_l1.organizations (name, slug) VALUES ('Test', 'test');
        INSERT INTO coach_l1.organization_members (org_id, user_id, role)
        SELECT id, 'administrator', 'admin' FROM coach_l1.organizations;
        INSERT INTO auth_l1.owners VALUES ('extra-1'), ('extra-2'), ('extra-3');
        INSERT INTO coach_l1.organization_members (org_id, user_id, role)
        SELECT o.id, member.owner_id, 'member'
        FROM coach_l1.organizations o CROSS JOIN auth_l1.owners member
        WHERE member.owner_id <> 'administrator';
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

    def signed(request, raw, path, action):
        assert request.scope["raw_path"] == path
        assert request.method == "GET" or isinstance(raw, bytes)
        owner = request.headers.get("x-test-owner", "reader")
        with as_owner(owner) as conn:
            return None, action({"conn": conn, "owner": owner})

    app = FastAPI()
    app.include_router(build_assessment_packs_router(signed, (), None))
    admin = {"x-test-owner": "administrator"}

    with as_owner("reader") as conn:
        assert len(active_assessment(conn, "reader")["questions_json"]) == 15
    for owner in ("reader", "other", "extra-1", "extra-2", "extra-3"):
        with as_owner(owner) as conn:
            save_snapshot(conn, owner, {
                "monthly_income": "10000000", "monthly_expenses": "5000000",
                "monthly_installments": "500000", "emergency_fund": "30000000", "currency_input_unit": "toman",
            })

    with TestClient(app) as client:
        cells = client.get(PUBLIC + "/packs").json()["items"]
        assert [item["pack_code"] for item in cells] == [
            "memar_wheel_24", "memar_ladder_5", "memar_job_satisfaction_6", "quick_15",
        ]
        assert client.get(ADMIN).status_code == 403
        assert client.get(PUBLIC + "/packs/memar_risk_allocation").status_code == 404
        quick = client.get(PUBLIC + "/packs/quick_15").json()["assessment"]
        assert len(quick["questions_json"]) == 15
        assert "scoring_config_json" not in quick and "created_by" not in quick

        def submit(code, answers):
            path = PUBLIC + "/packs/" + code
            assessment = client.get(path).json()["assessment"]
            assert client.get(PUBLIC + "/active", params={"pack_code": code}).json()[
                "assessment"
            ]["version_code"] == assessment["version_code"]
            payload = {"version_code": assessment["version_code"], "revision": 0}
            query = {"pack_code": code}
            draft = client.put(PUBLIC + "/draft", params=query, json={**payload, "answers": answers})
            assert draft.status_code == 200, draft.text
            assert client.get(PUBLIC + "/draft", params=query).json()["draft"]["answers_json"] == answers
            payload["revision"] = draft.json()["draft"]["revision"]
            result = client.post(PUBLIC + "/submit", params=query, json=payload)
            assert result.status_code == 200, result.text
            assert client.get(path).json()["draft"] is None
            assert client.get(path, headers={"x-test-owner": "other"}).json()["attempt"] is None
            return assessment, result.json()["attempt"]["computed_result_json"]

        wheel, wheel_result = submit("memar_wheel_24", {
            str(i): "5" if i <= 4 else "1" if 5 <= i <= 8 else "3" for i in range(1, 25)
        })
        assert len(wheel_result["axes"]) == 24 and len(wheel_result["domains"]) == 6
        assert wheel_result["strongest"] == ["خرج و پس‌انداز"]
        assert wheel_result["weakest"] == ["اعتبار و بدهی"]
        _, ladder = submit("memar_ladder_5", {"stage": "5", "_note": "درآمدم ثابت است."})
        assert ladder["selected_stage"] == 5
        assert ladder["system_stage"] in range(1, 6)
        assert ladder["stage_difference"] == 5 - ladder["system_stage"]
        _, job = submit("memar_job_satisfaction_6", {str(i): str(20 * (i - 1)) for i in range(1, 7)})
        assert [axis["score"] for axis in job["axes"]] == [0, 20, 40, 60, 80, 100]
        assert job["strongest"] == ["نگهداشت"]
        with as_owner("administrator") as conn:
            report = conn.execute("SELECT coach_l1.coach_hr_report('test') AS report").fetchone()["report"]
            assert report["suppressed"] is False

        old_version = ADMIN + "/" + str(wheel["id"])
        edit = client.put(old_version, headers=admin, json={"title": "عنوان بازبینی‌شده"})
        assert edit.status_code == 409 and "پیش‌نویس" in edit.json()["detail"]
        clone = client.post(ADMIN, headers=admin, json={"from_version_id": wheel["id"]}).json()
        assert clone["version_code"] == "memar_wheel_24-v2"
        new_version = ADMIN + "/" + str(clone["id"])
        assert client.put(new_version, headers=admin, json={"title": "چرخ زندگی مالی بازبینی‌شده"}).status_code == 200
        assert client.post(new_version + "/validate", headers=admin).json()["valid"]
        assert client.post(new_version + "/publish", headers=admin).json()["status"] == "published"
        # Directly reapplying 023 must leave new publications and retained seed rows alone.
        database.execute(raw_migration)
        state = client.get(PUBLIC + "/packs/memar_wheel_24").json()
        assert state["assessment"]["version_code"] == clone["version_code"]
        assert state["attempt"]["version_code"] == wheel["version_code"]
        assert state["attempt"]["computed_result_json"] == wheel_result
        assert any(row["id"] == wheel["id"] and row["status"] == "archived"
                   for row in client.get(ADMIN, headers=admin).json()["items"])

        bad = deepcopy(PACKS["memar_risk_allocation"])
        bad["scoring_config_json"]["bands"][1]["min"] = 22
        assert client.post(ADMIN + "/import", headers=admin, json=bad).status_code == 422
        exported = client.get(new_version + "/export", headers=admin).json()
        assert exported["pack_code"] == "memar_wheel_24"
        exported["pack_code"] = "admin_created"
        imported = client.post(ADMIN + "/import", headers=admin, json=exported)
        assert imported.status_code == 200, imported.text
        target = ADMIN + "/" + str(imported.json()["id"])
        assert client.post(target + "/publish", headers=admin).status_code == 200
        assert "admin_created" in {item["pack_code"] for item in client.get(PUBLIC + "/packs").json()["items"]}
        assert client.post(target + "/archive", headers=admin).status_code == 200
        assert client.get(PUBLIC + "/packs/admin_created").status_code == 404

    audit = database.execute("SELECT DISTINCT action FROM coach_l1.assessment_pack_audit").fetchall()
    assert {row[0] for row in audit} >= {"list","create","update","validate","publish","archive","export","import"}
    assert not run_migrations(database).applied
