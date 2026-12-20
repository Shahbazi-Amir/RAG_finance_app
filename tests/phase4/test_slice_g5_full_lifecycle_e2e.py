"""A continuous native-PostgreSQL journey through signed chat and Bearer REST."""

import json
import sqlite3
import time
from hashlib import sha256
from urllib.parse import urlencode
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from apps.api import product_session_api as legacy
from apps.api.standalone import connection
from src.phase3.auth.service_proof import BFFServiceVerifier
from src.phase3.storage.postgres.auth_session import issue
from src.phase4.billing.meter import metered_call
from src.phase4.orchestrator.hybrid_cache import GatewayPersonalizationAdapter
from test_slice_g4_dual_retrieval_and_hybrid_cache import (
    CURATED, QUESTION, build_dispatch, owner_id, postgres, publications, standalone_client,
)


FIRST = (
    "پیش‌نمایش ثبت درآمد ماهانه من ۲۰ میلیون تومان است؛ هزینه ماهانه من ۲۲ میلیون تومان است؛ "
    "اقساط ماهانه من ۲ میلیون تومان است؛ موجودی صندوق اضطراری من ۱ میلیون تومان است\n"
    "من سفالگرم؛ مستاجرم؛ هدفم خرید خانه در بلندمدتِ دو ساله است."
)
INTRO_FACTS = [
    {"field": "occupation", "value": "سفالگر", "ownership": "self"},
    {"field": "housing_status", "value": "مستاجر", "ownership": "self"},
    {"field": "goals_json", "value": {"title": "خرید خانه"}, "ownership": "self"},
]
ROADMAP = "نقشه راه و وضعیت مالی من را نشان بده"
CONSULTATION = "پرونده‌ام را برای دکتر مشاور بفرست"


class SignedChat:
    """Sign exact bytes and keep one database-backed BFF session per owner."""

    def __init__(self, client, db, monkeypatch):
        self.client = client
        self.signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = self.signer.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.issuer, self.audience = "urn:test:g5-bff", "urn:test:g5-api"
        verifier = BFFServiceVerifier(issuer=self.issuer, audience=self.audience, public_keys={"fixture": public})
        monkeypatch.setattr(legacy, "_config", lambda: verifier)
        monkeypatch.setattr(legacy, "_PRIVATE_STAGING_PROFILE", None)
        monkeypatch.setattr(legacy, "_conn", lambda _: connection("DB_APP_DSN", "history_app"))
        monkeypatch.setenv("G5_SESSIONS_DSN", make_conninfo(db.info.dsn, user="auth_sessions"))
        self.sessions = {}
        for subject in ("owner_a", "owner_b"):
            owner = owner_id(db, subject)
            with connection("G5_SESSIONS_DSN", "auth_sessions") as conn:
                self.sessions[subject] = issue(conn, owner, 0, idle_seconds=60, absolute_seconds=300)

    def request(self, subject, method, path, *, payload=None, params=None):
        body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else b""
        query = urlencode(params) if params else ""
        session = self.sessions[subject]
        now = int(time.time())
        claims = {
            "iss": self.issuer, "aud": self.audience, "iat": now, "nbf": now, "exp": now + 20,
            "jti": uuid4().hex, "method": method, "raw_path_sha256": sha256(path.encode()).hexdigest(),
            "raw_query_sha256": sha256(query.encode()).hexdigest(), "body_sha256": sha256(body).hexdigest(),
            "body_len": len(body), "session_ref": session.opaque, "owner_id": session.owner_id,
            "epoch": session.epoch, "generation": session.generation,
        }
        token = jwt.encode(claims, self.signer, algorithm="RS256", headers={"kid": "fixture", "typ": "JWT"})
        return self.client.request(method, path + ("?" + query if query else ""),
                                   headers={"Authorization": "BFF-Assertion " + token,
                                            "Content-Type": "application/json"}, content=body)

    def turn(self, subject, question, conversation=None):
        ident = uuid4().hex
        params = {"requested_conversation_id": conversation or "", "client_message_id": ident, "idempotency_key": ident}
        response = self.request(subject, "POST", "/v1/messages", payload={
            **params, "requested_conversation_id": conversation,
            "kind": "send_message_request", "contract_version": "product.v1", "question": question,
        })
        assert response.status_code == 202, response.text
        receipt = response.json()
        for _ in range(80):
            response = self.request(subject, "GET", "/v1/message-requests/live-result", params=params)
            assert response.status_code == 200, response.text
            result = response.json()
            if result["state"] != "PENDING":
                assert result["state"] == "READY", result
                return receipt, result
            time.sleep(.025)
        raise AssertionError(f"Chat did not finish: {result}")


def test_full_lifecycle(publications, standalone_client, monkeypatch, tmp_path):
    client, headers, db = standalone_client
    a, b = headers("owner_a"), headers("owner_b")
    admin, specialist = headers("editor", "admin"), headers("doctor", "specialist")

    def get(path, auth):
        response = client.get(path, headers=auth)
        assert response.status_code == 200, response.text
        return response.json()

    def post(path, auth, payload=None, status=200):
        response = client.post(path, headers=auth, json=payload)
        assert response.status_code == status, response.text
        return response.json()

    def execute(result, kind, *, auth=a, offer_field="chat_actions", confirm=False):
        offer = next(offer for offer in result[offer_field] if offer["action_type"] == kind)
        return post("/v1/coach/chat-actions/execute", auth, {**offer, "confirmed": confirm})

    assert db.info.server_version == 170011
    assert db.execute("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname='history_app'").fetchone() == (False, False)
    assert db.execute("SELECT max(name) FROM coach_release.migrations").fetchone()[0].startswith("041_")
    for auth in (a, b, admin, specialist):
        get("/v1/profile", auth)
    org = db.execute("SELECT id FROM coach_l1.organizations WHERE slug='g4-review'").fetchone()[0]
    db.execute("DELETE FROM coach_l1.organization_members WHERE org_id=%s", (org,))
    db.execute("""INSERT INTO coach_l1.organization_members(org_id,user_id,role)
                  VALUES (%s,%s,'admin'),(%s,%s,'specialist')""",
               (org, owner_id(db, "editor"), org, owner_id(db, "doctor")))

    def personalize(payload, _timeout):
        context = json.loads(payload["messages"][1]["content"])
        response = metered_call("hybrid_personalization", payload, lambda: {
            "usage": {"total_tokens": 23},
            "choices": [{"message": {"content": json.dumps({"focus": context["options"][0]})}}],
        })
        return response["choices"][0]["message"]["content"]

    def classify(payload, _timeout):
        question = json.loads(payload["messages"][1]["content"])["question"]
        if question == FIRST:
            result = {"action": "CLARIFY", "intent": "PERSONAL_CALC_NEEDED", "reply_text": "ثبت را بررسی می‌کنم.",
                      "qualitative_facts": INTRO_FACTS, "conversation_intent": "registration",
                      "financial_claims": [], "advisory_query": None}
        elif question in (ROADMAP, CONSULTATION):
            result = {"action": "DIRECT_REPLY", "intent": "COACH_VIEW", "reply_text": "نمای درخواستی آماده است.",
                      "requested_views": (["coaching_roadmap", "financial_health_summary", "checkin_progress"]
                                          if question == ROADMAP else ["consultation_package_preview"])}
        else:
            assert question == QUESTION
            result = {"action": "CALL_RAG", "intent": "FINANCIAL_KB", "standalone_query": question}
        return json.dumps(result, ensure_ascii=False)

    live, worker, producer = build_dispatch(
        tmp_path, enrichment=publications.reader, personalizer=GatewayPersonalizationAdapter("fixture", personalize))
    monkeypatch.setattr(live.orchestrator, "transport", classify)
    monkeypatch.setattr(legacy, "_arvan_service", lambda: live)
    monkeypatch.setattr("src.phase4.enrichment.reindex.configured_backend", lambda: publications.backend)
    monkeypatch.setenv("API_RUNNER_EXECUTION_MODE", "LIVE_DISPATCH")

    try:
        with TestClient(legacy.app) as signed_client:
            chat = SignedChat(signed_client, db, monkeypatch)
            first, onboarding = chat.turn("owner_a", FIRST)
            assert {"occupation", "housing_status", "goals_json"} <= set(onboarding["memory_updates"])
            assert get("/v1/profile", a)["snapshot"] is None
            memory = get("/v1/profile/memory", a)
            assert memory["occupation"] == "سفالگر"
            assert memory["goals_json"][0]["title"] == "خرید خانه"
            assert execute(onboarding, "confirm_financial_proposal", confirm=True)["ok"]
            assert get("/v1/profile", a)["snapshot"]["monthly_income_toman"] == 20_000_000

            second, coaching = chat.turn("owner_a", ROADMAP)
            assert first["resolved_conversation_id"] != second["resolved_conversation_id"]
            roadmap = next(card["roadmap"] for card in coaching["ui_cards"] if card["kind"] == "coaching_roadmap")
            assert set(roadmap) == {"emergency", "medium_term", "long_term", "learning"}
            assert any(item["title"] == "خرید خانه" for item in roadmap["long_term"])
            assert next(card for card in coaching["ui_cards"] if card["kind"] == "financial_health_summary")[
                "monthly_cashflow_toman"] == -4_000_000
            promoted = execute(coaching, "promote_roadmap_item")
            task = promoted["result"]["id"]
            assert execute(promoted, "toggle_action_task", offer_field="next_chat_actions")["ok"]
            saved = execute(coaching, "record_checkin")
            assert get("/v1/coaching/checkin", a)["completed_actions_count"] == saved["result"]["completed_actions_count"] == 1
            assert get("/v1/actions", a)["items"][0]["is_completed"]
            assert any(item["linked_action_id"] == task for bucket in get("/v1/coaching/roadmap", a).values() for item in bucket)
            assert not worker.called

            prefix = "/v1/admin/enrichment/drafts"
            draft = post(prefix, admin, {"kind": "approved_answer", "credit_role": "direct_author", "question": QUESTION,
                                         "content": CURATED, "source_title": "منبع علمی سفر آزمایشی"}, 201)
            path = prefix + "/" + draft["id"]
            for step in ("review", "approve", "publish", "sync"):
                changed = post(path + "/" + step, admin, {})
            assert changed["sync_status"] == "synced"
            post("/v1/profile", b, {"monthly_income": 50_000_000, "monthly_expenses": 20_000_000,
                                    "monthly_installments": 0, "emergency_fund": 80_000_000,
                                    "currency_input_unit": "toman"}, 201)
            _, cold = chat.turn("owner_a", QUESTION, second["resolved_conversation_id"])
            assert any(claim.get("provenance", {}).get("doc_id") == "enrichment-" + draft["id"]
                       for claim in cold["claims"])
            assert worker.call_count == 1
            worker.reset_mock()
            _, warm = chat.turn("owner_b", QUESTION)
            worker.assert_not_called()
            assert warm["claims"] == cold["claims"]
            assert warm["answer_markdown"] != cold["answer_markdown"]
            assert "سفالگر" not in repr(warm) and "خرید خانه" not in repr(warm)
            assert producer.call_args.args[1] == ()
            with sqlite3.connect(live.cache.path) as cache:
                stored = cache.execute("SELECT payload FROM response_cache").fetchall()
            assert stored and all("سفالگر" not in payload and "خرید خانه" not in payload for payload, in stored)
            assert db.execute("""SELECT count(*) FROM coach_l1.usage_events WHERE owner_id=%s
                                 AND event_key LIKE 'llm:hybrid_personalization:%%'""", (owner_id(db, "owner_b"),)).fetchone() == (1,)

            _, request = chat.turn("owner_a", CONSULTATION, second["resolved_conversation_id"])
            submitted = execute(request, "submit_consultation_request", confirm=True)
            case = submitted["result"]["case_code"]
            assert any(item["case_code"] == case for item in get("/v1/specialist/reviews", specialist)["items"])
            post(f"/v1/specialist/reviews/{case}/claim", specialist, {})
            dossier = get(f"/v1/reviews/{case}/package", specialist)["package"]
            assert dossier["financial_status"]["monthly_income_toman"] == 20_000_000
            assert dossier["qualitative_profile"]["occupation"] == "سفالگر"
            assert dossier["qualitative_profile"]["goals_json"][0]["title"] == "خرید خانه"

            assert client.get(f"/v1/reviews/{case}/package", headers=b).status_code == 404
            assert client.get(f"/v1/specialist/reviews/{case}", headers=b).status_code == 403
            assert get("/v1/reviews/my", b)["items"] == []
            assert get("/v1/actions", b)["items"] == []
            assert get("/v1/profile", b)["snapshot"]["monthly_income_toman"] == 50_000_000
            assert get("/v1/profile/memory", b)["revision"] == 0
            assert "خرید خانه" not in repr(get("/v1/coaching/roadmap", b))
            offer = next(row for row in coaching["chat_actions"] if row["action_type"] == "promote_roadmap_item")
            assert client.post("/v1/coach/chat-actions/execute", headers=b, json=offer).status_code == 404
            assert len(db.execute("SELECT claim_id FROM history_l1.external_dispatch_claims").fetchall()) == 5
    finally:
        live.close()
