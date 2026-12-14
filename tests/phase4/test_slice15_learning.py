"""Learning routes backed by the isolated PostgreSQL fixture."""

import re

import pytest

from src.phase4.assessments.learning import recommendation
from src.phase4.release.migrations import run_migrations
from test_slice10_assessment_packs import database  # noqa: F401


def test_recommendation_uses_gap_and_skips_completed_lessons():
    snapshot = {"monthly_income_toman": 10, "monthly_expenses_toman": 9, "monthly_installments_toman": 2}
    funds = {"emergency_target": "50", "is_emergency_complete": False}
    assessment = {"dimension_scores": {"debt": 20, "budgeting": 80}}
    assert recommendation(snapshot, funds, assessment, set())["code"] == "cash"
    assert recommendation(snapshot, funds, assessment, {"cash"})["code"] == "reserve"
    assert recommendation(snapshot, funds, assessment, {"cash", "reserve"})["code"] == "debt"
    assert recommendation(None, None, {"domains": [{"label": "مدیریت ریسک و بیمه", "score": 1}]}, set())["code"] == "risk"


def test_learning_dashboard_quizzes_certification_and_rls(database, monkeypatch):
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row
    from apps.api.routers.profile import build_profile_router

    assert any(name.startswith("027_") for name in run_migrations(database).applied)
    assert not run_migrations(database).applied
    monkeypatch.setenv("PHASE4_LEARNING_VIDEO_CASH", "https://www.aparat.com/v/example")
    monkeypatch.setenv("PHASE4_LEARNING_VIDEO_RESERVE", "https://invalid.example/v/example")

    class Denied(Exception):
        pass

    def signed(request: Request, raw, expected, action):
        assert request.scope["raw_path"] == expected
        owner = request.headers.get("x-owner")
        if owner not in ("reader", "other"):
            raise Denied()
        with database.transaction(), database.cursor(row_factory=dict_row) as cursor:
            cursor.execute("SET LOCAL ROLE history_app")
            cursor.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
            return None, action({"owner": owner, "conn": cursor})

    from fastapi.responses import JSONResponse
    app = FastAPI()
    app.include_router(build_profile_router(signed, (Denied,), lambda exc: JSONResponse({}, 403)))
    quizzes = {"cash": [0, 1, 2], "reserve": [2, 0, 1], "debt": [1, 0, 2], "saving": [0, 1, 2],
               "risk": [1, 0, 2], "choices": [2, 0, 1]}
    root = "/v1/learning"
    reader = {"x-owner": "reader"}
    other = {"x-owner": "other"}
    with TestClient(app) as client:
        catalog = client.get("/v1/learning/courses", headers={"x-owner":"reader"}).json()["courses"]
        assert [(course["title"],len(course["chapters"])) for course in catalog] == [("سواد مالی",8),("تربیت مربی",5)]
        assert all(course["progress"] == 0 for course in catalog)
        tutor = client.post("/v1/learning/coach", headers={"x-owner":"reader"},
                            json={"question":"چطور بدهی‌هامو کم کنم؟","connected":False}).json()
        assert tutor["reference"]["course"] == "financial" and tutor["reference"]["chapter_number"] == 3
        assert tutor["reference"]["lesson"] == "debt"
        for item, extra in (("lesson-agreement", {}), ("quiz-agreement", {"answers":[0,1]})):
            response = client.post("/v1/learning/activity", headers={"x-owner":"reader"},
                json={"course":"coaching","item":item,**extra})
            assert response.status_code == 200 and response.json()["score"] == 100
        assert client.get("/v1/learning/courses", headers={"x-owner":"reader"}).json()["courses"][1]["progress"] == 18
        assert client.get("/v1/learning/courses", headers={"x-owner":"other"}).json()["courses"][1]["progress"] == 0
        assert client.post("/v1/learning/certificate", headers={"x-owner":"reader"},
                           json={"name":"دارندهٔ اول","course":"coaching"}).status_code == 409
        for item, choices in (("listening",[1,0]),("diagnosis",[2,0]),("practice",[0,1]),("review",[2,0])):
            assert client.post("/v1/learning/activity", headers={"x-owner":"reader"},
                json={"course":"coaching","item":"lesson-"+item}).status_code == 200
            assert client.post("/v1/learning/activity", headers={"x-owner":"reader"},
                json={"course":"coaching","item":"quiz-"+item,"answers":choices}).status_code == 200
        assert client.post("/v1/learning/activity", headers={"x-owner":"reader"},
                           json={"course":"coaching","item":"pretest","answers":[0,1,2]}).status_code == 200
        proof = client.post("/v1/learning/certificate", headers={"x-owner":"reader"},
                            json={"name":"دارندهٔ اول","course":"coaching"}).json()
        assert proof["score"] == 100
        verified = client.post("/v1/learning/verify", headers={"x-owner":"other"},json={"code":proof["code"]}).json()
        assert verified["course_code"] == "coaching" and "recipient" not in verified

        assert client.get(root).status_code == 403
        assert client.get(root + "?owner=other", headers=reader).status_code == 422
        first = client.get(root, headers=reader).json()
        assert len(first["modules"]) == first["total"] == 6 and first["completed"] == 0
        assert first["recommendation"]["code"] == "cash"
        assert first["modules"][0]["video_url"] == "https://www.aparat.com/v/example"
        assert first["modules"][1]["video_url"] is None
        assert set(first["modules"][0]["questions"][0]) == {"text", "choices"}
        assert all(len(module["questions"]) == 3 and module["related"] for module in first["modules"])
        assert client.post(root+"/certificate", headers=reader, json={"name": "آزمایش‌گر"}).status_code == 409
        for invalid in ({}, {"module": "unknown", "answers": [0, 1, 2]},
                        {"module": "cash", "answers": [False, 1, 2]}, {"module": "cash", "answers": [1]}):
            assert client.post(root+"/quiz", headers=reader, json=invalid).status_code == 422
        failed = client.post(root+"/quiz", headers=reader, json={"module": "cash", "answers": [1, 2, 0]}).json()
        assert failed["correct"] == 0 and failed["dashboard"]["completed"] == 0

        for identity in (reader, other):
            for expected, (module, answers) in enumerate(quizzes.items(), 1):
                attempt = client.post(root+"/quiz", headers=identity, json={"module": module, "answers": answers})
                assert attempt.status_code == 200 and attempt.json()["dashboard"]["completed"] == expected
            assert client.post(root+"/certificate", headers=identity, json={"name": "آزمایش‌گر"}).status_code == 409
            database.execute(
                """INSERT INTO coach_l1.assessment_attempts (user_id,version_id,status,answers_json,computed_result_json,submitted_at)
                   SELECT %s,id,'submitted','{}','{"dimension_scores":{"debt":20}}',statement_timestamp()
                   FROM coach_l1.assessment_versions WHERE pack_code='quick_15' AND status='published'""", (identity["x-owner"],))
        again = client.post(root+"/quiz", headers=reader, json={"module": "cash", "answers": [1, 2, 0]}).json()
        assert again["dashboard"]["completed"] == 6 and again["dashboard"]["eligible"]
        issued = client.post(root+"/certificate", headers=reader, json={"name": "دارندهٔ اول"}).json()
        second = client.post(root+"/certificate", headers=other, json={"name": "دارندهٔ دوم"}).json()
        assert re.fullmatch(r"FIN-[A-F0-9]{32}", issued["code"]) and issued["code"] != second["code"]
        assert issued["recipient"] == "دارندهٔ اول" and issued["score"] == 100
        assert client.post(root+"/certificate", headers=reader, json={"name": "نام دیگر"}).json() == issued
        assert client.get(root, headers=reader).json()["certificate"] == issued
        assert client.get(root, headers=other).json()["certificate"] == second
        verified = client.post(root+"/verify", headers=other, json={"code": issued["code"]}).json()
        assert verified == {key: issued[key] for key in ("code", "issued_at", "score")}
        assert client.post(root+"/verify", headers=other, json={"code": "FIN-"+"A"*32}).status_code == 404
        with database.transaction():
            database.execute("SET LOCAL ROLE history_app")
            database.execute("SELECT set_config('app.owner_id','other',true)")
            assert database.execute("SELECT recipient FROM coach_l1.learning_certificates").fetchall() == [("دارندهٔ دوم",)]
