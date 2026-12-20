"""Run an authenticated release smoke against an isolated deployment and test identities."""

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import sys
from time import monotonic, sleep, time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey

from src.phase4.domain.validator import load_configuration
from src.phase4.orchestrator.cards import project_ui_cards


class SmokeError(RuntimeError):
    """A safe smoke failure message, free of credentials and response bodies."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass(frozen=True)
class Identity:
    owner_id: str
    session_ref: str
    epoch: int
    generation: int
    account_keys: tuple[str, ...] = ()


def load_identities(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    roles = ("member", "admin", "hr")
    require(isinstance(data, dict) and data.keys() == set(roles), "Expected member, admin and hr identities")
    identities = {}
    for role in roles:
        entry = data[role]
        require(isinstance(entry, dict)
                and {"owner_id", "session_ref", "epoch", "generation"} <= entry.keys()
                and entry.keys() <= {"owner_id", "session_ref", "epoch", "generation", "account_keys"},
                "Invalid identity fields")
        owner, session = entry["owner_id"], entry["session_ref"]
        epoch, generation = entry["epoch"], entry["generation"]
        accounts = entry.get("account_keys", [])
        require(
            isinstance(owner, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", owner)
            and isinstance(session, str) and re.fullmatch(r"[A-Za-z0-9_-]{43,256}", session)
            and type(epoch) is int and epoch >= 0 and type(generation) is int and generation >= 0
            and isinstance(accounts, list) and len(accounts) <= 2
            and all(isinstance(key, str) and re.fullmatch(r"[a-f0-9]{64}", key) for key in accounts),
            "Invalid identity values",
        )
        identities[role] = Identity(owner, session, epoch, generation, tuple(accounts))
    require(len({identity.owner_id for identity in identities.values()}) == 3, "Smoke identities must be distinct")
    return identities


def require(condition, message):
    if not condition:
        raise SmokeError(message)


class SignedClient:
    def __init__(self, base_url, *, issuer, audience, kid, key, identities, tls=None, allow_loopback_http=False):
        url = urlsplit(base_url)
        loopback = allow_loopback_http and url.scheme == "http" and url.hostname in ("127.0.0.1", "::1")
        require((url.scheme == "https" and tls is not None or loopback) and url.hostname
                and url.username is None and url.password is None and not url.query and not url.fragment
                and url.path in ("", "/"), "The smoke target must be an HTTPS origin with mTLS")
        require(isinstance(key, RSAPrivateKey) and key.key_size >= 2048, "An approved RSA signing key is required")
        self.base = base_url.rstrip("/")
        self.issuer, self.audience, self.kid, self.key = issuer, audience, kid, key
        self.identities = identities
        handlers = [ProxyHandler({}), NoRedirect()]
        if tls is not None:
            handlers.append(HTTPSHandler(context=tls))
        self.opener = build_opener(*handlers)

    def request(self, role, method, path, *, query=(), payload=None, expected=(200,), response_type=dict):
        raw_query = urlencode(query)
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode() if payload is not None else b""
        identity = self.identities[role]
        now = int(time())
        claims = {
            "iss": self.issuer, "aud": self.audience, "iat": now, "nbf": now, "exp": now + 25,
            "jti": secrets.token_urlsafe(24), "method": method,
            "raw_path_sha256": sha256(path.encode()).hexdigest(),
            "raw_query_sha256": sha256(raw_query.encode()).hexdigest(),
            "body_sha256": sha256(body).hexdigest(), "body_len": len(body),
            "owner_id": identity.owner_id, "session_ref": identity.session_ref,
            "epoch": identity.epoch, "generation": identity.generation,
        }
        if path == "/v1/messages" and identity.account_keys:
            claims["account_keys"] = list(identity.account_keys)
        token = jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": self.kid, "typ": "JWT"})
        headers = {"Authorization": "BFF-Assertion " + token, "Accept": "application/json"}
        if body:
            headers["Content-Type"] = "application/json"
        request = Request(self.base + path + ("?" + raw_query if raw_query else ""),
                          data=body if body else None, headers=headers, method=method)
        try:
            try:
                response = self.opener.open(request, timeout=10)
            except HTTPError as exc:
                response = exc
            with response:
                require(response.status in expected, f"{method} {path}: unexpected HTTP {response.status}")
                raw = response.read(1_048_577)
        except (URLError, TimeoutError, OSError):
            raise SmokeError(f"{method} {path}: transport failed") from None
        try:
            require(len(raw) <= 1_048_576, f"{method} {path}: response too large")
            document = json.loads(raw)
        except (ValueError, RecursionError):
            raise SmokeError(f"{method} {path}: invalid JSON") from None
        require(isinstance(document, response_type), f"{method} {path}: invalid response shape")
        return document


def _percent(value):
    return type(value) in (float, int) and 0 <= value <= 100


def _report_checks(client, suppressed_org, report_org):
    require(suppressed_org != report_org, "Distinct below-threshold and reportable cohorts are required")
    require(all(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", org) for org in (suppressed_org, report_org)),
            "Invalid smoke organization slug")
    low = client.request("hr", "GET", "/v1/hr/report", query=(("org", suppressed_org),))
    require(low.keys() == {"suppressed", "min_required"} and low["suppressed"] is True
            and type(low["min_required"]) is int and low["min_required"] >= 5,
            "HR report must suppress every metric below the threshold")
    high = client.request("hr", "GET", "/v1/hr/report", query=(("org", report_org),))
    require(high.keys() == {"suppressed", "participation_rate", "average_score", "distribution", "priorities"}
            and high["suppressed"] is False
            and _percent(high["participation_rate"]) and _percent(high["average_score"]),
            "HR report must contain only approved aggregate fields")
    distribution, priorities = high["distribution"], high["priorities"]
    require(isinstance(distribution, dict) and distribution.keys() == {"green", "yellow", "red"}
            and all(_percent(value) for value in distribution.values())
            and abs(round(sum(distribution.values()) - 100, 1)) <= 0.2
            and isinstance(priorities, list)
            and all(item in ("debt", "savings", "emergency") for item in priorities),
            "Invalid aggregate distribution or priorities")


def _coaching_checks(client):
    memory = client.request("member", "GET", "/v1/profile/memory")
    require(type(memory.get("revision")) is int and memory["revision"] >= 0
            and isinstance(memory.get("goals_json"), list), "Invalid qualitative memory response")

    roadmap = client.request("member", "GET", "/v1/coaching/roadmap")
    buckets = {"emergency", "medium_term", "long_term", "learning"}
    require(buckets <= roadmap.keys() and all(isinstance(roadmap[key], list) for key in buckets),
            "Coaching roadmap is missing its four buckets")

    checkin = client.request("member", "GET", "/v1/coaching/checkin")
    require(isinstance(checkin.get("progress_delta"), dict) and isinstance(checkin.get("missing_signals"), list),
            "Invalid coaching check-in response")

    # An unissued offer must be rejected before the member's check-in can be written.
    marker = secrets.token_hex(32)
    rejection = client.request("member", "POST", "/v1/coach/chat-actions/execute", payload={
        "action_type": "record_checkin", "action_id": "offer-" + marker, "idempotency_key": "cg3-" + marker,
        "label_fa": "ثبت چک‌این", "requires_confirmation": False, "payload": {},
    }, expected=(404,))
    require("CHAT_ACTION_NOT_FOUND" in (rejection.get("detail"), rejection.get("error")),
            "An unissued check-in offer must be rejected by the chat action handler")

    bank = client.request("member", "GET", "/v1/qa-bank", query=(("limit", 1),))
    items = bank.get("items")
    require(isinstance(items, list) and len(items) <= 1
            and all(isinstance(item, dict) and item.get("credit_role") in ("direct_author", "editorial_supervision")
                    for item in items), "Invalid published question bank response")

    plans = client.request("member", "GET", "/v1/billing/plans", response_type=list)
    require(plans and all(isinstance(plan, dict) and isinstance(plan.get("code"), str)
                          and {"question_limit", "token_limit"} <= plan.keys() for plan in plans),
            "Billing plans are missing quota fields")


def run_smoke(client, suppressed_org, report_org, *, timeout=160, poll_interval=1,
              chat_card_kinds=frozenset({"financial_health", "capability_ladder", "action_30d"})):
    """Exercise signed reads and synthetic member writes on a deployed API."""
    _, _, quiz = load_configuration()
    require(timeout > 0 and poll_interval >= 0, "Invalid smoke polling configuration")
    client.request("member", "GET", "/v1/admin/overview", expected=(403,))
    client.request("member", "GET", "/v1/hr/report", expected=(403,))
    overview = client.request("admin", "GET", "/v1/admin/overview")
    require({"users", "profiles", "submitted_assessments", "action_completion_rate", "knowledge_sources"} <= overview.keys(),
            "Admin overview missing release fields")
    _report_checks(client, suppressed_org, report_org)

    profile = {"monthly_income": 20_000_000, "monthly_expenses": 10_000_000,
               "monthly_installments": 4_000_000, "emergency_fund": 42_000_000, "currency_input_unit": "toman"}
    saved = client.request("member", "POST", "/v1/profile", payload=profile, expected=(201,)).get("snapshot")
    latest = client.request("member", "GET", "/v1/profile").get("snapshot")
    require(isinstance(saved, dict) and saved == latest and saved.get("computed_metrics", {}).get("dti") == .2,
            "Profile save/read or deterministic metrics mismatch")

    active = client.request("member", "GET", "/v1/assessments/active").get("assessment")
    require(isinstance(active, dict) and active.get("version_code") == quiz["version_code"]
            and active.get("questions_json") == quiz["questions_json"] and len(active["questions_json"]) == 15,
            "Unexpected active assessment version")
    result = active.get("submitted_result")
    submitted_now = result is None
    if submitted_now:
        draft = client.request("member", "GET", "/v1/assessments/draft").get("draft")
        revision = 0
        if isinstance(draft, dict) and draft.get("version_code") == active["version_code"]:
            revision = draft.get("revision")
            require(type(revision) is int and revision > 0, "Invalid persisted assessment revision")
        version = {"version_code": active["version_code"]}
        answers = {ident: max(scores, key=scores.get)
                   for ident, scores in quiz["scoring_rules_json"]["choice_points"].items()}
        draft = client.request("member", "PUT", "/v1/assessments/draft",
                               payload={**version, "revision": revision, "answers": answers}).get("draft")
        require(isinstance(draft, dict) and draft.get("answers_json") == answers
                and type(draft.get("revision")) is int, "Assessment draft did not persist")
        attempt = client.request("member", "POST", "/v1/assessments/submit",
                                 payload={**version, "revision": draft["revision"]}).get("attempt")
        require(isinstance(attempt, dict) and attempt.get("status") == "submitted",
                "Assessment was not submitted")
        result = attempt.get("computed_result_json")
    require(isinstance(result, dict) and _percent(result.get("score"))
            and isinstance(result.get("dimension_scores"), dict) and len(result["dimension_scores"]) == 5,
            "Assessment result is missing its five dimension scores")

    proposed = client.request("member", "POST", "/v1/actions", payload={"generate": True},
                              expected=(201,)).get("items")
    persisted = client.request("member", "GET", "/v1/actions").get("items")
    require(isinstance(proposed, list) and len(proposed) >= 3 and proposed == persisted,
            "Generated action checklist did not persist")

    _coaching_checks(client)

    client_id, key = "smoke_" + secrets.token_hex(12), "smoke_" + secrets.token_hex(16)
    payload = {"kind": "send_message_request", "contract_version": "product.v1",
               "client_message_id": client_id, "idempotency_key": key, "requested_conversation_id": None,
               "question": "درآمد ۲۰ میلیون تومان، هزینه ۱۰ میلیون تومان، قسط ۴ میلیون تومان، صندوق اضطراری ۴۲ میلیون تومان"}
    client.request("member", "POST", "/v1/messages", payload=payload, expected=(202,))
    correlation = (("requested_conversation_id", ""), ("client_message_id", client_id), ("idempotency_key", key))
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        response = client.request("member", "GET", "/v1/message-requests/live-result", query=correlation)
        if response.get("state") == "PENDING":
            sleep(min(poll_interval, max(0, deadline - monotonic())))
            continue
        cards = response.get("ui_cards")
        require(response.get("kind") == "arvan_staging_live_result"
                and response.get("contract_version") == "staging.arvan_live_result.v1"
                and response.get("state") == "READY" and isinstance(response.get("reply"), str)
                and bool(response["reply"].strip()) and isinstance(cards, list)
                and project_ui_cards(cards) == cards
                and {item["kind"] for item in cards} == chat_card_kinds,
                "Chat did not return the expected private card channel")
        health = next(item for item in cards if item["kind"] == "financial_health")
        require(health["origin"] == "message" and health.get("dti") == .2, "Chat calculator result mismatch")
        return {"ok": True, "assessment": "submitted" if submitted_now else "existing_submission_verified",
                "hr_threshold": "both_cohorts_verified", "chat_cards": len(cards)}
    raise SmokeError("Timed out waiting for the chat result")


def main():
    def setting(key):
        value = os.getenv("PHASE4_SMOKE_" + key, "").strip()
        require(bool(value), f"PHASE4_SMOKE_{key} is required")
        return value

    try:
        tls = ssl.create_default_context(cafile=setting("CA_FILE"))
        tls.load_cert_chain(setting("CLIENT_CERT_FILE"), setting("CLIENT_KEY_FILE"))
        key = serialization.load_pem_private_key(Path(setting("SIGNING_KEY_FILE")).read_bytes(), password=None)
        client = SignedClient(
            setting("URL"), issuer=setting("ISSUER"), audience=setting("AUDIENCE"), kid=setting("KID"),
            key=key, identities=load_identities(setting("IDENTITIES_FILE")), tls=tls,
        )
        result = run_smoke(client, setting("SUPPRESSED_ORG"), setting("REPORT_ORG"))
    except SmokeError as exc:
        print(f"Smoke failed: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError, KeyError, jwt.PyJWTError):
        print("Smoke failed: invalid deployment credentials, configuration or API response.", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
