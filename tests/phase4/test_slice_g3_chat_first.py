"""G3 owner-scoped chat cards and commands on native PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from types import SimpleNamespace
import time
from unittest.mock import Mock
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt
from psycopg.conninfo import make_conninfo

from apps.api import product_session_api as legacy
from apps.api.schemas import ChatCard
from apps.api.standalone import connection
from pydantic import TypeAdapter
from src.phase3.auth.service_proof import BFFServiceVerifier
from src.phase3.rag_runtime.arvan_live_dispatch import ArvanLiveDispatch
from src.phase3.storage.postgres.auth_session import issue
from src.phase4.orchestrator.chat_actions import turn_views
from src.phase4.orchestrator.cleo import coach_turn_with_receipt
from src.phase4.orchestrator.router import Orchestrator
from test_slice_e2_rls_and_contracts import postgres, standalone_client  # noqa: F401
from test_slice_g2_coaching_brain import profile

EXECUTE = "/v1/coach/chat-actions/execute"
VIEWS = {
    "وضعیت مالیم چطوره؟": "financial_health_summary",
    "پله مالی من چیه؟": "competency_ladder",
    "نقشه راهم چیه؟": "coaching_roadmap",
    "گزارش پیشرفت و چک‌این من": "checkin_progress",
    "اقدام‌های این هفته‌ام رو نشون بده": "action_checklist",
    "تراکنش‌های این ماهم": "ledger_summary",
    "یه آزمون مالی برام بیار": "assessment_card",
    "کدوم درس رو بخونم؟": "learning_recommendation",
    "پرونده‌ام رو بفرست برای دکتر مشاور": "consultation_package_preview",
    "سهمیه و پلنم چقدر مونده؟": "plan_quota_status",
}


def turn(client, auth, question):
    response = client.post("/v1/coach/turns", headers=auth,
                           json={"question": question, "idempotency_key": uuid4().hex})
    assert response.status_code == 200, response.text
    return response.json()


def action(response, kind):
    return next(item for item in response["chat_actions"] if item["action_type"] == kind)


def run(client, auth, command, status=200):
    response = client.post(EXECUTE, headers=auth, json=command)
    assert response.status_code == status, response.text
    return response.json()


def owner_id(db, subject):
    return db.execute("SELECT owner_id FROM auth_l1.identity_links WHERE subject=%s", (subject,)).fetchone()[0]


def test_all_live_views_and_single_understanding_call(standalone_client):
    client, headers, db = standalone_client
    assert db.info.server_version == 170011
    a = headers("owner_a")
    profile(client, a, income=20, expenses=16, installments=10, reserve=5)
    owner = owner_id(db, "owner_a")
    adapter = TypeAdapter(ChatCard)
    for question, view in VIEWS.items():
        offline = turn(client, a, question)
        assert [card["kind"] for card in offline["ui_cards"]] == [view]
        assert isinstance(offline["chat_actions"], list)
        transport = Mock(return_value=json.dumps({
            "action": "DIRECT_REPLY", "intent": "COACH_VIEW", "reply_text": "نمای درخواستی آماده است.",
            "requested_views": [view],
        }))
        router = Orchestrator(model="fixture", transport=transport, rewrite_follow_up=lambda query, _: query)
        with connection("DB_APP_DSN", "history_app") as conn, conn.transaction():
            conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
            decision = router.route(question)
            live = coach_turn_with_receipt(conn, owner, {"question": question, "idempotency_key": uuid4().hex},
                                          understanding=decision)
        transport.assert_called_once()
        [card] = live["ui_cards"]
        assert card["kind"] == view
        adapter.validate_python(card)
        if view == "coaching_roadmap":
            assert set(card["roadmap"]) == {"emergency", "medium_term", "long_term", "learning"}
        if view == "financial_health_summary":
            assert card["monthly_cashflow_toman"] == -6
            assert set(card["three_funds"]["balances"]) == {"emergency", "savings", "giving"}


def test_execute_reflects_rest_and_concurrent_replay(standalone_client):
    client, headers, db = standalone_client
    a, b = headers("owner_a"), headers("owner_b")
    profile(client, a, income=20, expenses=16, installments=10, reserve=5)
    road = turn(client, a, "نقشه راهم چیه؟")
    promote = action(road, "promote_roadmap_item")
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, replay = list(pool.map(lambda _: run(client, a, promote), range(2)))
    assert first == replay
    assert len(client.get("/v1/actions", headers=a).json()["items"]) == 1
    assert first["result"]["id"] == client.get("/v1/actions", headers=a).json()["items"][0]["id"]
    linked = client.get("/v1/coaching/roadmap", headers=a).json()
    assert any(item["linked_action_id"] == first["result"]["id"] for item in linked["emergency"])
    toggle = next(item for item in first["next_chat_actions"] if item["action_type"] == "toggle_action_task")
    run(client, b, toggle, 404)
    run(client, a, {**toggle, "payload": {**toggle["payload"], "is_completed": False}}, 409)
    done = run(client, a, toggle)
    assert done["refreshed_cards"][0]["items"][0]["is_completed"]
    assert client.get("/v1/actions", headers=a).json()["items"][0]["is_completed"]

    checkin = action(turn(client, a, "گزارش پیشرفت و چک‌این من"), "record_checkin")
    assert run(client, a, checkin) == run(client, a, checkin)
    assert db.execute("SELECT count(*) FROM coach_l1.coaching_checkins").fetchone() == (1,)

    assessment = turn(client, a, "یه آزمون مالی برام بیار")
    choice = action(assessment, "answer_assessment_step")
    alternate = [item for item in assessment["chat_actions"] if item != choice][0]
    saved = run(client, a, choice)
    draft = client.get("/v1/assessments/draft", headers=a).json()["draft"]
    assert saved["result"]["answers_json"] == draft["answers_json"]
    assert saved["refreshed_cards"][0]["step"]["revision"] == draft["revision"]
    run(client, a, alternate, 409)
    while saved["result"]["status"] == "draft":
        saved = run(client, a, saved["next_chat_actions"][0])
    assert saved["result"]["computed_result_json"]["score"] >= 0
    assert client.get("/v1/assessments/draft", headers=a).json()["draft"] is None

    case = action(turn(client, a, "پرونده‌ام رو بفرست برای دکتر مشاور"), "submit_consultation_request")
    run(client, a, case, 409)
    submitted = run(client, a, {**case, "confirmed": True})
    assert client.get("/v1/reviews/my", headers=a).json()["items"][0]["case_code"] == submitted["result"]["case_code"]
    run(client, a, {**case, "action_type": "unknown"}, 422)

    lesson = action(turn(client, a, "کدوم درس رو بخونم؟"), "complete_lesson_step")
    assert run(client, a, lesson)["result"]["lesson"] == lesson["payload"]["lesson"]
    status = action(turn(client, a, "نقشه راهم چیه؟"), "update_roadmap_item_status")
    assert run(client, a, status)["result"]["status"] == status["payload"]["status"]


def test_proposals_and_signed_cross_owner_denial(standalone_client, monkeypatch):
    client, headers, db = standalone_client
    a, b = headers("owner_a"), headers("owner_b")
    profile(client, a, income=20, expenses=16, installments=10, reserve=5)
    client.get("/v1/profile", headers=b)
    proposal = action(turn(client, a, "پیش‌نمایش ثبت تراکنش هزینه ۱۰۰۰ تومان در تاریخ 2026-12-20"),
                      "confirm_financial_proposal")
    assert client.get("/v1/ledger", headers=a).json()["items"] == []
    run(client, a, proposal, 409)

    signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = signer.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    issuer, audience = "urn:test:bff", "urn:test:api"
    verifier = BFFServiceVerifier(issuer=issuer, audience=audience, public_keys={"test": public})
    monkeypatch.setattr(legacy, "_config", lambda: verifier)
    monkeypatch.setattr(legacy, "_conn", lambda _: connection("DB_APP_DSN", "history_app"))
    monkeypatch.setenv("G3_SESSION_DSN", make_conninfo(db.info.dsn, user="auth_sessions"))

    def signed(subject, body):
        owner = owner_id(db, subject)
        with connection("G3_SESSION_DSN", "auth_sessions") as conn:
            session = issue(conn, owner, 0, idle_seconds=60, absolute_seconds=300)
        now = int(time.time())
        claims = dict(iss=issuer, aud=audience, iat=now, nbf=now, exp=now+20,
                      jti=uuid4().hex, method="POST", raw_path_sha256=sha256(EXECUTE.encode()).hexdigest(),
                      raw_query_sha256=sha256(b"").hexdigest(), body_sha256=sha256(body).hexdigest(),
                      body_len=len(body), session_ref=session.opaque, owner_id=owner, epoch=session.epoch,
                      generation=session.generation)
        return {"Authorization": "BFF-Assertion " + jwt.encode(
            claims, signer, algorithm="RS256", headers={"kid": "test", "typ": "JWT"})}

    body = json.dumps({**proposal, "confirmed": True}).encode()
    with TestClient(legacy.app) as direct:
        assert direct.post(EXECUTE, headers=signed("owner_b", body), content=body).status_code == 404
        result = direct.post(EXECUTE, headers=signed("owner_a", body), content=body)
        assert result.status_code == 200, result.text
    assert result.json() == run(client, a, {**proposal, "confirmed": True})
    assert len(client.get("/v1/ledger", headers=a).json()["items"]) == 1
    assert client.get("/v1/ledger", headers=b).json()["items"] == []

    edit = action(turn(client, a, "پیش‌نمایش ثبت درآمد ماهانهٔ من ۴۵ میلیون تومان شد"), "confirm_financial_proposal")
    profile(client, a, income=42, expenses=16, installments=10, reserve=5)
    run(client, a, {**edit, "confirmed": True}, 409)


def test_personal_advice_bypasses_public_cache_and_private_boundaries(standalone_client):
    client, headers, db = standalone_client
    a = headers("owner_a")
    profile(client, a, income=20, expenses=16, installments=10, reserve=5)
    owner = owner_id(db, "owner_a")
    question = "برای بهتر شدن بودجه‌ام چه کنم؟"
    transport = Mock(return_value=json.dumps({
        "action": "CALL_RAG", "intent": "FINANCIAL_KB", "standalone_query": question,
    }))
    router = Orchestrator(model="fixture", transport=transport, rewrite_follow_up=lambda query, _: query)
    dispatch = ArvanLiveDispatch(None, Mock(), orchestrator=router)
    dispatch.cache = Mock()
    dispatch.semantic_cache = Mock()
    dispatch._schedule_retrieval = Mock()
    dispatch.attempt_ids["key"] = ("attempt", owner)
    binding = SimpleNamespace(owner_user_id=owner, attempt_trace_id="trace")

    def financial_gate(decision):
        with connection("DB_APP_DSN", "history_app") as conn, conn.transaction():
            conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
            private = turn_views(conn, owner, "scope", active_question, decision)
        return {**private, "continue_advisory": True} if private else None

    try:
        active_question = question
        dispatch._orchestrate("key", binding, "message", question, (), financial_gate=financial_gate)
        transport.assert_called_once()
        assert dispatch._schedule_retrieval.call_args.kwargs["cache_checked"]
        dispatch.semantic_cache.lookup.assert_not_called()
        private = dispatch.attempt_financial["key"]
        assert private["positioning_question"].count("؟") == 1
        assert private["chat_actions"]
        assert private["ui_cards"]
        generation = dispatch._schedule_retrieval.call_args.args[4]
        assert private["positioning_question"] not in str(generation)

        for active_question, output in (
            ("اگر کسی نقشه راه بخواهد چه؟", {"action": "CALL_RAG", "intent": "FINANCIAL_KB",
                                           "standalone_query": "اگر کسی نقشه راه بخواهد چه؟",
                                           "requested_views": ["coaching_roadmap"]}),
            ("هوای فردا چطور است؟", {"action": "DIRECT_REPLY", "intent": "OUT_OF_SCOPE",
                                    "reply_text": "خارج از حوزه", "requested_views": ["coaching_roadmap"]}),
        ):
            transport.return_value = json.dumps(output)
            assert financial_gate(router.route(active_question)) is None
    finally:
        dispatch.close()


def test_preview_message_and_execute_share_native_owner_state(standalone_client, monkeypatch):
    client, headers, db = standalone_client
    a = headers("owner_a")
    profile(client, a, income=20, expenses=16, installments=10, reserve=5)
    owner = owner_id(db, "owner_a")
    monkeypatch.setenv("DEPLOY_MODE", "ip_test")
    monkeypatch.setenv("P4_DB_NAME", "phase4_ephemeral")
    monkeypatch.setenv("P4_PUBLIC_ORIGIN", "http://preview.test")
    from infra.phase4 import preview

    transport = Mock(return_value=json.dumps({
        "action": "DIRECT_REPLY", "intent": "COACH_VIEW", "reply_text": "نقشهٔ راه آماده است.",
        "requested_views": ["coaching_roadmap"],
    }))
    monkeypatch.setattr(preview, "_preview_model", lambda: ("fixture", transport))
    monkeypatch.setattr(preview, "_connect", lambda: connection("DB_APP_DSN", "history_app"))
    monkeypatch.setattr(preview, "OWNERS", {"member-1": owner})
    monkeypatch.setattr(preview, "_REPLIES", preview.OrderedDict())
    auth = {"origin": "http://preview.test", "x-p4-preview-actor": "member-1"}
    key = uuid4().hex
    with TestClient(preview.app) as web:
        reference = {"client_message_id": key, "idempotency_key": key}
        assert web.post("/v1/messages", headers=auth, json={
            **reference, "question": "نقشه راهم چیه؟",
        }).status_code == 202
        result = web.get("/v1/message-requests/live-result", headers=auth, params=reference).json()
        transport.assert_called_once()
        assert result["ui_cards"][0]["kind"] == "coaching_roadmap"
        cmd = action(result, "promote_roadmap_item")
        executed = run(web, auth, cmd)
        assert any(row["id"] == executed["result"]["id"] for row in client.get("/v1/actions", headers=a).json()["items"])
