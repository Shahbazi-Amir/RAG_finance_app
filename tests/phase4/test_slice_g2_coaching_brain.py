"""Coaching journeys over the real Phase 3 baseline and migrations 018–041."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import time
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt
import psycopg
from psycopg.conninfo import make_conninfo
import pytest

from apps.api import product_session_api as legacy
from apps.api.standalone import connection
from src.phase3.auth.service_proof import BFFServiceVerifier
from src.phase3.storage.postgres.auth_session import issue
from src.phase4.coaching.checkin import build_coaching_brief
from test_slice_e2_rls_and_contracts import postgres, standalone_client  # noqa: F401

BASE = "/v1/coaching"


def profile(client, headers, *, income, expenses, installments, reserve):
    response = client.post("/v1/profile", headers=headers, json={
        "monthly_income": income, "monthly_expenses": expenses, "monthly_installments": installments,
        "emergency_fund": reserve, "currency_input_unit": "toman",
    })
    assert response.status_code == 201, response.text


def submit_base_assessment(client, headers):
    assessment = client.get("/v1/assessments/active", headers=headers).json()["assessment"]
    answers = {q["id"]: next(iter(q["choices"])) for q in assessment["questions_json"]}
    payload = {"version_code": assessment["version_code"], "revision": 0}
    draft = client.put("/v1/assessments/draft", headers=headers, json={**payload, "answers": answers})
    assert draft.status_code == 200, draft.text
    payload["revision"] = draft.json()["draft"]["revision"]
    response = client.post("/v1/assessments/submit", headers=headers, json=payload)
    assert response.status_code == 200, response.text


def test_roadmap_rules_positioning_and_idempotent_promotion(standalone_client):
    client, headers, db = standalone_client
    assert db.info.server_version == 170011
    a, b = headers("owner_a"), headers("owner_b")
    missing = client.get(BASE + "/checkin", headers=a).json()
    assert missing["missing_signals"] == ["financial_snapshot", "qualitative_goal", "base_assessment"]
    assert missing["next_positioning_question"].count("؟") == 1
    assert missing["progress_delta"]["score_delta"] is None

    profile(client, a, income=20, expenses=16, installments=10, reserve=5)
    first = client.get(BASE + "/roadmap", headers=a).json()
    assert set(first) == {"emergency", "medium_term", "long_term", "learning"}
    assert [row["item_key"] for row in first["emergency"]] == ["cash-deficit", "high-debt"]
    assert first["learning"][0]["linked_lesson_code"] == "cash"
    assert first["learning"][0]["linked_worksheet_code"] == "purchase_filter"
    assert client.get(BASE + "/checkin", headers=a).json()["missing_signals"][0] == "debt_details"

    path = BASE + "/roadmap/items/" + first["emergency"][0]["id"]
    result = client.patch(path, headers=a, json={"status": "completed"})
    assert result.status_code == 200, result.text
    item_count = db.execute("SELECT count(*) FROM coach_l1.coaching_roadmap_items").fetchone()
    refreshed = client.post(BASE + "/roadmap/refresh", headers=a).json()
    assert refreshed == client.post(BASE + "/roadmap/refresh", headers=a).json()
    assert refreshed["emergency"][0]["status"] == "completed"
    with ThreadPoolExecutor(max_workers=2) as pool:
        promotions = list(pool.map(lambda _: client.post(path + "/to-action", headers=a), range(2)))
    assert all(result.status_code == 200 for result in promotions)
    assert promotions[0].json() == promotions[1].json()
    assert len(client.get("/v1/actions", headers=a).json()["items"]) == 1
    assert db.execute("SELECT count(*) FROM coach_l1.coaching_roadmap_items").fetchone() == item_count
    assert db.execute(
        "SELECT is_current FROM coach_l1.coaching_roadmap_items WHERE item_key='profile'"
    ).fetchone() == (False,)

    profile(client, b, income=40, expenses=20, installments=2, reserve=100)
    response = client.put("/v1/profile/memory", headers=b, json={"goals_json": [
        {"title": "آموزش شغلی", "horizon": "medium"}, {"title": "آمادگی بازنشستگی", "horizon": "long"},
    ]})
    assert response.status_code == 200, response.text
    healthy = client.get(BASE + "/roadmap", headers=b).json()
    assert healthy["emergency"] == []
    assert healthy["medium_term"][0]["title"] == "آموزش شغلی"
    assert [row["title"] for row in healthy["long_term"] if row["source_goal_ref"]] == ["آمادگی بازنشستگی"]
    assert healthy["long_term"][0]["item_key"] == "invest"
    assert healthy["learning"][0]["linked_worksheet_code"] == "investment_charter"

    submit_base_assessment(client, b)
    complete = client.get(BASE + "/checkin", headers=b).json()
    assert complete["missing_signals"] == []
    assert complete["next_positioning_question"] is None
    assert complete["reassessment_due"] is False
    assert client.patch(path, headers=b, json={"status": "active"}).status_code == 404
    assert client.post(path + "/to-action", headers=b).status_code == 404


def test_checkin_deltas_stalled_actions_and_replay(standalone_client):
    client, headers, db = standalone_client
    a = headers("owner_a")
    profile(client, a, income=20, expenses=16, installments=10, reserve=5)
    submit_base_assessment(client, a)
    first = client.post(BASE + "/checkin", headers=a).json()
    assert first["next_best_action"]["title"] == "یک هزینهٔ قابل کاهش این هفته را مشخص کنید"
    assert first["id"] == client.post(BASE + "/checkin", headers=a).json()["id"]

    task = {"title": "ثبت مخارج", "category": "budget", "priority": "high", "source": "manual"}
    done = client.post("/v1/actions", headers=a, json=task).json()["items"][0]
    stalled = client.post("/v1/actions", headers=a, json={**task, "title": "مرور سررسید"}).json()["items"][0]
    db.execute("UPDATE coach_l1.action_tasks SET updated_at=now()-interval '8 days' WHERE id=%s", (stalled["id"],))
    assert client.patch("/v1/actions/" + done["id"], headers=a, json={"is_completed": True}).status_code == 200
    profile(client, a, income=40, expenses=20, installments=2, reserve=100)

    with ThreadPoolExecutor(max_workers=2) as pool:
        receipts = list(pool.map(lambda _: client.post(BASE + "/checkin", headers=a), range(2)))
    assert all(receipt.status_code == 201 for receipt in receipts)
    second, replay = (receipt.json() for receipt in receipts)
    assert second == replay
    assert second["id"] != first["id"]
    assert second["progress_delta"]["score_delta"] == second["health_score"] - first["health_score"] > 0
    assert second["progress_delta"]["emergency_months_delta"] > 0
    assert second["progress_delta"]["competency_step_delta"] > 0
    assert second["progress_delta"]["completed_actions_count_delta"] == 1
    assert [row["id"] for row in second["stalled_actions"]] == [stalled["id"]]
    assert second["next_best_action"]["action_id"] == stalled["id"]
    assert second["reassessment_due"] is True
    assert second == client.post(BASE + "/checkin", headers=a).json()
    assert db.execute("SELECT count(*) FROM coach_l1.coaching_checkins").fetchone() == (2,)

    owner = db.execute("SELECT owner_id FROM auth_l1.identity_links WHERE subject='owner_a'").fetchone()[0]
    with connection("DB_APP_DSN", "history_app") as conn, conn.transaction():
        conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        brief = build_coaching_brief(conn, owner)
        assert brief["next_best_action_kind"] == "action"
        assert stalled["title"] not in str(brief)


def test_native_rls_bearer_and_signed_bff(standalone_client, monkeypatch):
    client, headers, db = standalone_client
    a, b = headers("owner_a"), headers("owner_b")
    profile(client, a, income=20, expenses=16, installments=10, reserve=5)
    created = client.post(BASE + "/checkin", headers=a).json()
    road = client.get(BASE + "/roadmap", headers=a).json()
    path = BASE + "/roadmap/items/" + road["emergency"][0]["id"]
    assert client.get(BASE + "/checkin", headers=b).json()["health_score"] is None

    signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = signer.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    issuer, audience = "urn:test:bff", "urn:test:api"
    verifier = BFFServiceVerifier(issuer=issuer, audience=audience, public_keys={"test": public})
    monkeypatch.setattr(legacy, "_config", lambda: verifier)
    monkeypatch.setattr(legacy, "_conn", lambda _: connection("DB_APP_DSN", "history_app"))
    monkeypatch.setenv("G2_SESSION_DSN", make_conninfo(db.info.dsn, user="auth_sessions"))
    owners = dict(db.execute("SELECT subject,owner_id FROM auth_l1.identity_links").fetchall())

    def signed(subject, method, path, body=b""):
        owner = owners[subject]
        with connection("G2_SESSION_DSN", "auth_sessions") as conn:
            session = issue(conn, owner, 0, idle_seconds=60, absolute_seconds=300)
        now = int(time.time())
        claims = dict(iss=issuer, aud=audience, iat=now, nbf=now, exp=now+20, jti=uuid4().hex,
                      method=method, raw_path_sha256=sha256(path.encode()).hexdigest(),
                      raw_query_sha256=sha256(b"").hexdigest(), body_sha256=sha256(body).hexdigest(),
                      body_len=len(body), session_ref=session.opaque, owner_id=owner, epoch=session.epoch,
                      generation=session.generation)
        return {"Authorization": "BFF-Assertion " + jwt.encode(
            claims, signer, algorithm="RS256", headers={"kid": "test", "typ": "JWT"})}

    with TestClient(legacy.app) as direct:
        for transport in (client, direct):
            checkin = BASE + "/checkin"
            receipt = transport.post(checkin, headers=signed("owner_a", "POST", checkin))
            assert receipt.status_code == 201, receipt.text
            assert receipt.json()["id"] == created["id"]
            private = transport.get(checkin, headers=signed("owner_b", "GET", checkin)).json()
            assert private["health_score"] is None
            body = b'{"status":"dismissed"}'
            denied = transport.patch(path, headers=signed("owner_b", "PATCH", path, body), content=body)
            assert denied.status_code == 404

    with connection("DB_APP_DSN", "history_app") as conn, conn.transaction():
        conn.execute("SELECT set_config('app.owner_id', %s, true)", (owners["owner_b"],))
        assert conn.execute("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user").fetchone() == {
            "rolsuper": False, "rolbypassrls": False,
        }
        for table in ("coaching_roadmap_items", "coaching_checkins"):
            assert conn.execute(f"SELECT DISTINCT owner_id FROM coach_l1.{table} WHERE owner_id=%s",
                                (owners["owner_a"],)).fetchall() == []
            assert conn.execute(f"UPDATE coach_l1.{table} SET owner_id=owner_id WHERE owner_id=%s",
                                (owners["owner_a"],)).rowcount == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute(
                """INSERT INTO coach_l1.coaching_roadmap_items
                   (id,owner_id,item_key,bucket,title,rationale,priority_rank,horizon_label,rule_version)
                   VALUES (%s,%s,'cross-owner','emergency','private','private',1,'week','g2-v1')""",
                (uuid4(), owners["owner_a"]),
            )
