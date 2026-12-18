from uuid import uuid4

import pytest
from psycopg.rows import dict_row

from src.phase4.assessments.hub import catalog, chat_assessment, grouping
from src.phase4.assessments.packs import PackForbidden
from src.phase4.assessments.service import latest_draft, save_draft
from src.phase4.release.migrations import MIGRATIONS, run_migrations
from src.phase4.reviews import audio
from src.phase4.reviews.service import ReviewError, consultation_case, consultation_request, specialist_review
from test_slice8_release_pack import _BASELINE, postgres


@pytest.fixture
def database(postgres):
    postgres.execute(_BASELINE)
    run_migrations(postgres)
    postgres.execute("""
        INSERT INTO auth_l1.owners VALUES ('owner-two'), ('doctor'), ('administrator');
        INSERT INTO coach_l1.organizations(name,slug) VALUES ('Review','review');
        INSERT INTO coach_l1.organization_members(org_id,user_id,role)
          SELECT id,'doctor','specialist' FROM coach_l1.organizations;
        INSERT INTO coach_l1.organization_members(org_id,user_id,role)
          SELECT id,'administrator','admin' FROM coach_l1.organizations;
        SET ROLE history_app;
    """)
    postgres.row_factory = dict_row
    return postgres


def actor(conn, owner):
    conn.execute("SELECT set_config('app.owner_id',%s,false)", (owner,))


def test_consultation_gate_package_and_private_audio(database, tmp_path, monkeypatch):
    conn = database
    assert MIGRATIONS[-1] == "036_phase4_consultation_audio_and_assessment_hub.sql"
    actor(conn, "owner-one")
    for table in ("consultation_packages", "consultation_audio", "assessment_categories"):
        result = conn.execute("SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=%s::regclass",
                              ("coach_l1." + table,)).fetchone()
        assert all(result.values())
        with pytest.raises(Exception):
            conn.execute("SELECT * FROM coach_l1." + table)
    request = {"key": str(uuid4()), "question": "بودجه", "concern": "بدهی"}
    incomplete = consultation_request(conn, request)
    assert incomplete["error"] == "profile_incomplete" and len(incomplete["missing_fields"]) == 4
    conn.execute("""INSERT INTO coach_l1.financial_snapshots
           (owner_id,monthly_income_toman,monthly_expenses_toman,monthly_installments_toman,
            emergency_fund_toman,currency_input_unit,formula_version,computed_metrics)
           VALUES ('owner-one',20,10,4,42,'toman','1','{}')""")
    case = consultation_request(conn, request)["case_code"]
    assert consultation_request(conn, request)["case_code"] == case
    packet = consultation_case(conn, "package", case)["package"]
    assert packet["question"] == "بودجه" and packet["financial_status"]["monthly_income_toman"] == 20
    assert packet["assessments"] == []
    actor(conn, "owner-two")
    with pytest.raises(ReviewError) as denied:
        consultation_case(conn, "package", case)
    assert denied.value.status == 404
    actor(conn, "doctor")
    with pytest.raises(ReviewError):
        consultation_case(conn, "package", case)
    specialist_review(conn, "claim", case, {})
    assert consultation_case(conn, "package", case)["package"] == packet
    directory = tmp_path / "audio"
    directory.mkdir(mode=0o700)
    monkeypatch.setenv("PHASE4_CONSULTATION_AUDIO_DIR", str(directory))
    data = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"test"
    with pytest.raises(ReviewError):
        audio.upload(conn, case, "wav", b"not audio", [])
    with conn.transaction():
        uploaded = audio.upload(conn, case, "wav", data, [])
    assert not uploaded["published"] and "storage_key" not in uploaded
    actor(conn, "owner-one")
    with pytest.raises(ReviewError):
        audio.download(conn, case)
    actor(conn, "doctor")
    with pytest.raises(ReviewError):
        consultation_case(conn, "publish", case)
    specialist_review(conn, "decision", case, {"decision": "approved", "response": "پاسخ متخصص"})
    consultation_case(conn, "publish", case)
    actor(conn, "owner-one")
    assert audio.download(conn, case) == (data, "audio/wav")
    actor(conn, "owner-two")
    with pytest.raises(ReviewError):
        audio.download(conn, case)


def test_grouping_and_chat_shared_attempt(database):
    conn = database
    actor(conn, "administrator")
    grouping(conn, {"pack_code": "quick_15", "category": "سلامت", "level": 1,
                    "estimated_minutes": 5, "priority": 1, "chat_key": "quick-chat"})
    actor(conn, "owner-one")
    assert catalog(conn, "owner-one", {"category": "سلامت"})["items"][0]["pack_code"] == "quick_15"
    with pytest.raises(PackForbidden):
        grouping(conn, {"pack_code": "quick_15", "category": "سلامت", "level": 1,
                        "estimated_minutes": 5, "priority": 1, "chat_key": "quick-chat"})
    with conn.transaction():
        state = chat_assessment(conn, "owner-one", {"chat_key": "quick-chat", "operation": "start"})
    assert latest_draft(conn, "owner-one", "quick_15")["revision"] == state["revision"]
    question = state["next_question"]
    with conn.transaction():
        save_draft(conn, "owner-one", {"pack_code": "quick_15", "version_code": state["version_code"],
                  "revision": state["revision"], "answers": {question["id"]: next(iter(question["choices"]))}})
        state = chat_assessment(conn, "owner-one", {"chat_key": "quick-chat", "operation": "start"})
    assert state["next_question"]["id"] != question["id"]
    for _ in range(14):
        question = state["next_question"]
        assert question
        with conn.transaction():
            state = chat_assessment(conn, "owner-one", {
                "pack_code": "quick_15", "operation": "answer", "version_code": state["version_code"],
                "revision": state["revision"], "question_id": question["id"], "answer": next(iter(question["choices"])),
            })
    assert state["status"] == "submitted" and state["result"] is not None
    assert catalog(conn, "owner-one", {"status": "submitted"})["items"][0]["pack_code"] == "quick_15"
    conn.execute("""INSERT INTO coach_l1.financial_snapshots
           (owner_id,monthly_income_toman,monthly_expenses_toman,monthly_installments_toman,
            emergency_fund_toman,currency_input_unit,formula_version,computed_metrics)
           VALUES ('owner-one',20,10,4,42,'toman','1','{}')""")
    case = consultation_request(conn, {"key": str(uuid4()), "question": "بودجه", "concern": "بدهی"})["case_code"]
    packet = consultation_case(conn, "package", case)["package"]
    assert packet["assessments"][0]["pack_code"] == "quick_15"
    assert packet["assessments"][0]["result"] == state["result"]
    actor(conn, "owner-two")
    assert not catalog(conn, "owner-two", {"status": "submitted"})["items"]


def test_signed_new_routes(database, tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient
    from apps.api.routers.assessment_packs import build_assessment_packs_router
    from apps.api.routers.reviews import build_reviews_router

    conn = database
    actor(conn, "owner-one")
    conn.execute("""INSERT INTO coach_l1.financial_snapshots
           (owner_id,monthly_income_toman,monthly_expenses_toman,monthly_installments_toman,
            emergency_fund_toman,currency_input_unit,formula_version,computed_metrics)
           VALUES ('owner-one',20,10,4,42,'toman','1','{}')""")
    directory = tmp_path / "audio-api"
    directory.mkdir(mode=0o700)
    monkeypatch.setenv("PHASE4_CONSULTATION_AUDIO_DIR", str(directory))

    class Denied(Exception):
        pass

    def signed(request, raw, expected, action):
        assert request.scope["raw_path"] == expected
        owner = request.headers.get("x-test-owner")
        if not owner:
            raise Denied()
        with conn.transaction():
            actor(conn, owner)
            return None, action({"owner": owner, "conn": conn})

    def error(exc):
        return JSONResponse({"error": "AUTH_REQUIRED"}, 401)

    app = FastAPI()
    app.include_router(build_reviews_router(signed, (Denied,), error))
    app.include_router(build_assessment_packs_router(signed, (Denied,), error))
    with TestClient(app) as client:
        user = {"x-test-owner": "owner-one"}
        doctor = {"x-test-owner": "doctor"}
        other = {"x-test-owner": "owner-two"}
        assert client.get("/v1/assessments/hub").status_code == 401
        assert client.get("/v1/assessments/hub", headers=user).status_code == 200
        link = client.post("/v1/coach/assessments", headers=user,
                           json={"pack_code": "quick_15", "operation": "link"})
        assert link.json()["assessment_url"] == "/v1/assessments/packs/quick_15"
        response = client.post("/v1/reviews/consultation", headers=user, json={
            "key": str(uuid4()), "question": "بودجه", "concern": "بدهی",
        })
        assert response.status_code == 201
        code = response.json()["case_code"]
        owner_path = "/v1/reviews/" + code
        staff_path = "/v1/specialist/reviews/" + code
        assert client.get(owner_path + "/package", headers=other).status_code == 404
        assert client.post(staff_path + "/claim", headers=doctor, json={}).status_code == 200
        data = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"test"
        assert client.post(staff_path + "/audio/wav", headers=doctor, content=data).status_code == 201
        assert client.get(owner_path + "/audio", headers=user).status_code == 404
        assert client.post(staff_path + "/decision", headers=doctor, json={
            "decision": "approved", "response": "پاسخ متخصص",
        }).status_code == 200
        assert client.post(staff_path + "/audio-publish", headers=doctor, json={}).status_code == 200
        response = client.get(owner_path + "/audio", headers=user)
        assert response.status_code == 200 and response.content == data
        assert response.headers["content-type"] == "audio/wav"
        assert client.get(owner_path + "/audio", headers=other).status_code == 404
