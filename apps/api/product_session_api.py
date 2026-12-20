"""Product-session History, scoped Send and revoke routes.

The original History product.v1 implementation and DB 005/004 share one
transaction on the authorized history_app connection. Private staging uses
trusted mTLS, signed session admission and explicit producer startup.
"""
from __future__ import annotations

import json
import ipaddress
import logging
import os
import re
import sqlite3
import time
import threading
from pathlib import Path

import psycopg
from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import JSONResponse
from jsonschema import ValidationError
from starlette.concurrency import run_in_threadpool
from psycopg import IsolationLevel
from psycopg.rows import dict_row

from apps.api import history_api as history
from apps.api.product_message_fixture import answer_from_fixture
from apps.api.routers.actions import build_actions_router
from apps.api.routers.coaching import build_coaching_router
from apps.api.routers.chat_actions import build_chat_actions_router
from apps.api.routers.admin import build_admin_router
from apps.api.routers.assessment_packs import build_assessment_packs_router
from apps.api.routers.assessments import build_assessments_router
from apps.api.routers.reviews import build_reviews_router
from apps.api.routers.enrichment import build_enrichment_router
from apps.api.routers.billing import build_billing_router
from apps.api.routers.support import build_support_router
from src.phase4.billing import service as billing_service
from src.phase4.enrichment.service import KnowledgeGapHook
from apps.api.routers.memar import build_memar_router
from apps.api.routers.documents import build_documents_router
from apps.api.routers.profile import build_profile_router
from src.phase3.rag_runtime.staging_no_dispatch import prepare_post_commit_no_dispatch
from src.phase3.rag_runtime.claim_citation_graph import (
    CitationGraphDenied, inspect_answer_citation_graph,
)
from src.phase3.rag_runtime.dispatch_claim_bridge import (
    DispatchClaimDenied, claim_within_signed_t2,
    after_definitive_commit, owner_scoped_claim_status, flag_reporter_unknown,
)
from src.phase3.rag_runtime.arvan_turn_policy import QuotaExceeded
from src.phase3.rag_runtime.arvan_live_dispatch import (
    BUSY_RETRY_SECONDS, is_follow_up, public_terminal_result, user_live_result,
)
from src.phase3.rag_runtime.dispatch_claim_test_stub import CountOnlyGatewayStub
from src.phase3.rag_runtime.staging_invited_result_fixture import (
    InvitedBinding, FixedInvitedGatewayStub, PrivateFixtureResultLedger,
    VERSION as INVITED_RESULT_VERSION, WARNING as INVITED_WARNING,
    session_ref_digest,
)
from src.phase3.rag_runtime.staging_invited_result_contract import (
    validate_ci_invited_result,
)
from src.phase3.rag_runtime.no_dispatch_handler import NoDispatchHandler
from src.phase3.rag_runtime.staging_preflight import PreflightDenied
from src.phase3.rag_runtime.retrieved_sources import (
    CONTRACT as SOURCES_CONTRACT, CHUNKS_SHA256, ENGINE_SHA256,
)
from src.phase3.rag_runtime.staging_service_bootstrap import (
    PrivateStagingEngineConfig, build_private_no_dispatch_handler,
)
from src.phase3.auth.staging_service_profile import (
    PrivateStagingProfile, StagingConfigDenied, db_attributes_approved,
)
from src.phase3.auth.service_proof import (
    BFFServiceVerifier, TrustRejected, assertion_from_asgi_headers, wire_request,
)
from src.phase3.auth.private_http_no_store import PrivateHttpNoStore
from src.phase3.auth.transactional_admission import (
    AdmissionSerializationUnavailable, DeviceSessionRejected, protected_transaction,
)
from src.phase3.auth.idp_session_id import valid_idp_session_id
from src.phase3.auth.keycloak_device_revocation import (
    device_revocation_credential, revoke_keycloak_sessions,
)
from src.phase3.storage.postgres import auth_session
# Use the same repository module as History, including its exception classes.
from repository import (
    finalize_t3, latest_attempts_by_message, mark_attempt, soft_delete_conversation, start_t2,
    update_conversation_sidebar, list_folders, mutate_folder,
)
from src.phase3.storage.postgres.service_replay import PostgresDurableReplayStore
from src.phase4.assessments.context import attach_memar_card, load_chat_presentation, load_context_for_owner
from src.phase4.orchestrator.cards import build_presentation, message_finances, project_ui_cards

app = FastAPI(title="Product Session API H1 isolated", docs_url=None,
              redoc_url=None, openapi_url=None)
# Defense-in-depth: private responses stay uncached even for framework 4xx.
app.add_middleware(PrivateHttpNoStore)
_REPLAY = PostgresDurableReplayStore()
# Server-injected only after Ops verifies runner CLI/digest and DB authority.
# An environment toggle alone NEVER installs or authorizes this handler.
_SERVER_NO_DISPATCH_TASK = None
# Optional network-free CI-only Gateway counter. No production dispatch client.
_CI_CLAIM_STUB = None
_CI_DISPATCH_REPORTER_DSN = None
# CI-only fixed synthetic response receipt, never Product History or private staging.
_CI_INVITED_RESULT_STORE = None
# Only explicitly injected from a trusted Ops startup; never from an HTTP/env toggle.
_PRIVATE_STAGING_PROFILE = None
_PRIVATE_STAGING_VERIFIER = None
_ARVAN_LIVE_DISPATCH = None
_REVOKE_PATH = b"/internal/auth/session/v1/revoke-one"
_HISTORY_PATH = b"/v1/conversations"
_SEND_PATH = b"/v1/messages"
_STATUS_PATH = b"/v1/message-requests/status"
_ENGINE_STATUS_PATH = b"/v1/message-requests/engine-status"
_RETRIEVED_SOURCES_PATH = b"/v1/message-requests/retrieved-sources"
_CLAIM_TEST_STATUS_PATH = b"/v1/message-requests/claim-test-status"
_ARVAN_RESULT_PATH = b"/v1/message-requests/live-result"
_INVITED_RESULT_PATH = b"/v1/message-requests/invited-live-result"
_CONVERSATION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
_SESSION_ROLES = {"history": "history_app", "revoke": "auth_revoker"}


def _config():
    if _PRIVATE_STAGING_PROFILE is not None:
        return _PRIVATE_STAGING_VERIFIER
    if os.getenv("CI") != "true" or os.getenv("GITHUB_ACTIONS") != "true":
        raise RuntimeError("ISOLATED_CI_ONLY")
    path = os.environ.get("API_PRODUCT_PROOF_PUBLIC_KEY_PATH", "")
    if not path.startswith("/tmp/") or ".." in path:
        raise RuntimeError("PRODUCT_PROOF_CONFIG")
    issuer = os.getenv("API_PRODUCT_PROOF_ISSUER", "")
    audience = os.getenv("API_PRODUCT_PROOF_AUDIENCE", "")
    kid = os.getenv("API_PRODUCT_PROOF_KID", "")
    if not kid or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", kid):
        raise RuntimeError("PRODUCT_PROOF_CONFIG")
    return BFFServiceVerifier(issuer=issuer, audience=audience,
                              public_keys={kid: Path(path).read_bytes()})


def _conn(operation: str):
    if operation not in _SESSION_ROLES:
        raise RuntimeError("AUTH_INVALID_ROLE")
    key = "DB_APP_DSN" if operation == "history" else "AUTH_REVOKER_DSN"
    dsn = (_PRIVATE_STAGING_PROFILE.dsn(operation)
           if _PRIVATE_STAGING_PROFILE is not None else os.getenv(key, ""))
    opts = psycopg.conninfo.conninfo_to_dict(dsn)
    if _PRIVATE_STAGING_PROFILE is not None:
        if not db_attributes_approved(opts, operation):
            raise RuntimeError("PRIVATE_STAGING_DB_DENIED")
    elif (opts.get("host") != "127.0.0.1" or opts.get("port") != "5432"
            or opts.get("dbname") != "history_ci"
            or opts.get("user") != _SESSION_ROLES[operation]):
        raise RuntimeError("CI_DSN_NOT_ALLOWED")
    conn = psycopg.connect(dsn, autocommit=True, row_factory=dict_row,
                           connect_timeout=5)
    try:
        role = conn.execute(
            "SELECT rolname,rolsuper,rolbypassrls FROM pg_roles "
            "WHERE rolname=current_user").fetchone()
        if (role is None or role["rolname"] != _SESSION_ROLES[operation]
                or role["rolsuper"] or role["rolbypassrls"]):
            raise RuntimeError("CI_ROLE_DENIED")
        return conn
    except BaseException:
        conn.close()
        raise


def _err(status: int, code: str):
    return JSONResponse(status_code=status,
                        content={"error": code},
                        headers={"Cache-Control": "no-store"})


def _signed_history(request, raw_body, expected_path, action, *, coherent_read=False):
    # Service assertions cannot substitute for real private transport identity.
    if (_PRIVATE_STAGING_PROFILE is not None
            and not _PRIVATE_STAGING_PROFILE.allowed_peer(request.scope)):
        raise TrustRejected()
    if request.scope.get("raw_path") != expected_path:
        raise TrustRejected()
    token = assertion_from_asgi_headers(request.scope)
    method, path, query, body = wire_request(request.scope, raw_body)
    verifier = _config()
    proof = verifier.verify(token, method=method, raw_path=path,
                            raw_query=query, raw_body=body)
    with _conn("history") as conn:
        if coherent_read:
            # 005 writes replay state, so use a writable snapshot. Repository
            # reads must inherit it rather than SET TRANSACTION in a savepoint.
            conn.isolation_level = IsolationLevel.REPEATABLE_READ
        with protected_transaction(
            conn, verifier=verifier, replay_store=_REPLAY,
            compact_assertion=token, method=method,
            raw_path=path, raw_query=query, body=body,
        ) as owner:
            ctx = {"owner": owner, "conn": conn, "request_id": history.uid(),
                   "trace_id": history.uid(), "session_transaction": True,
                   "session_ref_sha256": session_ref_digest(proof.session_ref),
                   "session_epoch": proof.epoch,
                   "session_generation": proof.generation,
                   "account_keys": proof.account_keys}
            result = action(ctx)
    return proof, result


def _live_result_wire(result):
    cards = []
    if isinstance(result, dict) and "ui_cards" in result:
        result = dict(result)
        cards = project_ui_cards(result.pop("ui_cards"))
    result = user_live_result(result)
    if cards and result["state"] == "READY":
        result = {**result, "ui_cards": cards}
    if result["outcome"] == "NO_ANSWER":
        return {**result, "error_code": "NOT_IN_SOURCES"}
    if result["state"] == "REVIEW_REQUIRED":
        return {**result, "error_code": "UNUSABLE_RESPONSE"}
    if result["state"] == "UNKNOWN":
        code = "TIMEOUT" if result.get("failure") == "TIMEOUT" else "TEMPORARY_UNAVAILABLE"
        return {**result, "error_code": code}
    return result


def _history_error(exc):
    if isinstance(exc, (PreflightDenied, sqlite3.Error, AdmissionSerializationUnavailable)):
        code = ("TEMPORARILY_UNAVAILABLE" if isinstance(exc, AdmissionSerializationUnavailable)
                else "ENGINE_STATUS_UNAVAILABLE")
        response = history._safe_error(503, code, "technical", "History unavailable.")
        response.headers["X-Chat-Error-Code"] = "TEMPORARY_UNAVAILABLE"
        return response
    if isinstance(exc, TrustRejected):
        response = history._safe_error(401, "AUTH_REQUIRED", "authorization",
                                       "Authentication required.")
        response.headers["X-Chat-Error-Code"] = "QUOTA_OR_SESSION_EXPIRED"
        if isinstance(exc, DeviceSessionRejected):
            response.headers["X-Product-Session-Invalid"] = "1"
        return response
    status, code, category = history._exception_code(exc)
    response = history._safe_error(status, code, category, "History unavailable.")
    if status == 503:
        response.headers["X-Chat-Error-Code"] = "TEMPORARY_UNAVAILABLE"
    if status == 503 and code == "ENGINE_BUSY":
        response.headers["Retry-After"] = str(BUSY_RETRY_SECONDS)
    return response


_HISTORY_ERRORS = (PreflightDenied, sqlite3.Error,
                   AdmissionSerializationUnavailable, TrustRejected,
                   history.ApiFailure, history.NotFound,
                   history.Conflict, history.IntegrityAnomaly, ValidationError,
                   psycopg.Error, RuntimeError, OSError, TypeError)


app.include_router(build_profile_router(_signed_history, _HISTORY_ERRORS, _history_error))

app.include_router(build_assessment_packs_router(_signed_history, _HISTORY_ERRORS, _history_error))
app.include_router(build_assessments_router(_signed_history, _HISTORY_ERRORS, _history_error))
app.include_router(build_actions_router(_signed_history, _HISTORY_ERRORS, _history_error))
app.include_router(build_coaching_router(_signed_history, _HISTORY_ERRORS, _history_error))
app.include_router(build_chat_actions_router(_signed_history, _HISTORY_ERRORS, _history_error))
app.include_router(build_admin_router(_signed_history, _HISTORY_ERRORS, _history_error))
app.include_router(build_reviews_router(_signed_history, _HISTORY_ERRORS, _history_error))
app.include_router(build_enrichment_router(_signed_history, _HISTORY_ERRORS, _history_error))
app.include_router(build_billing_router(_signed_history, _HISTORY_ERRORS, _history_error))
app.include_router(build_support_router(_signed_history, _HISTORY_ERRORS, _history_error))
_knowledge_gap_hook = KnowledgeGapHook(lambda: _conn("history"))
app.include_router(build_memar_router(_signed_history, _HISTORY_ERRORS, _history_error))
app.include_router(build_documents_router(_signed_history, _HISTORY_ERRORS, _history_error))


def _assessment_chat_context(owner):
    return load_context_for_owner(_conn, owner)


def _assessment_chat_presentation(owner, question):
    figures = message_finances(question)
    try:
        with _conn("history") as conn, conn.transaction():
            conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
            presentation = load_chat_presentation(conn, owner, figures)
    except (psycopg.Error, OSError, RuntimeError):
        logging.getLogger(__name__).warning("PHASE4_CHAT_PRESENTATION_UNAVAILABLE")
        presentation = build_presentation(figures=figures)
    from dataclasses import replace
    from src.phase4.assessments.context import load_private_coaching_brief
    presentation = replace(presentation, private_brief_loader=lambda: load_private_coaching_brief(_conn, owner))
    return attach_memar_card(presentation, _conn, owner, question)

_HISTORY_EVENT_LOCK = threading.Lock()


def _signed_read(request, path, action, *, coherent_read=False):
    # Bounded correlation for ordinary signed History/status reads only.
    # No actor, header, URL, body or exception details enter this event.
    route = ("list" if path == _HISTORY_PATH else
             "status" if path == _STATUS_PATH else
             "detail" if path.startswith(_HISTORY_PATH + b"/") and path.endswith(b"/messages") else None)
    started = time.monotonic_ns()
    correlation = {}
    phase = "admission"
    failure = {}
    def observe(ctx):
        nonlocal phase
        if route is not None:
            correlation.update(request_id=ctx["request_id"], trace_id=ctx["trace_id"])
        phase = "action"
        result = action(ctx)
        phase = "commit"
        return result
    try:
        try:
            _, response = _signed_history(request, b"", path, observe,
                                          coherent_read=coherent_read)
        except AdmissionSerializationUnavailable:
            if route != "list":
                raise
            # The failed transaction rolled back the replay insert. Verify the
            # same proof again and admit it against a fresh database snapshot.
            phase = "admission"
            failure = {"transaction_retries": 1}
            _, response = _signed_history(request, b"", path, observe,
                                          coherent_read=coherent_read)
    except _HISTORY_ERRORS as exc:
        response = _history_error(exc)
        if route is not None:
            doc = json.loads(response.body)
            correlation = {k: doc[k] for k in ("request_id", "trace_id")}
            if route == "list" and response.status_code == 503:
                if isinstance(exc, (AdmissionSerializationUnavailable,
                                    psycopg.errors.SerializationFailure,
                                    psycopg.errors.DeadlockDetected)):
                    kind = "transaction_conflict"
                elif isinstance(exc, psycopg.OperationalError):
                    kind = "database_unavailable"
                elif isinstance(exc, psycopg.Error):
                    kind = "database_error"
                elif isinstance(exc, history.ApiFailure) and exc.code == "CURSOR_CONFIGURATION":
                    kind = "cursor_configuration"
                elif isinstance(exc, history.IntegrityAnomaly):
                    kind = "integrity_anomaly"
                else:
                    kind = "unclassified"
                failure.update(failure_phase=phase, failure_kind=kind)
    response.headers["Cache-Control"] = "no-store"
    if route is not None:
        assert all(isinstance(correlation.get(k), str) and
                   re.fullmatch(r"[0-9a-f]{32}", correlation[k])
                   for k in ("request_id", "trace_id"))
        response.headers["X-Request-ID"] = correlation["request_id"]
        response.headers["X-Trace-ID"] = correlation["trace_id"]
        event = dict(event="signed_history_read", route=route,
                     status=response.status_code,
                     elapsed_ms=(time.monotonic_ns()-started)//1_000_000,
                     **correlation, **failure)
        # A complete structured line is one write, serialized among all
        # signed History reader threads. Never expose actor or raw request.
        with _HISTORY_EVENT_LOCK:
            print("F3_HISTORY_EVENT " + json.dumps(event, sort_keys=True), flush=True)
    return response


@app.get("/v1/conversations")
def session_conversations(request: Request):
    return _signed_read(request, _HISTORY_PATH,
                        lambda ctx: history.conversations(
                            request, {**ctx, "derive_title": _arvan_service() is not None, "signed_sidebar": True}),
                        coherent_read=True)


@app.post("/v1/conversations")
async def session_create_conversation(request: Request):
    query = request.scope.get("query_string", b"")
    if not re.fullmatch(rb"folder=[0-9a-f]{32}", query):
        return _err(422, "INVALID_REQUEST")
    folder = query[7:].decode("ascii")
    try:
        payload, raw = await history._read_body(request, "create_conversation_request", include_raw=True)
        _, receipt = await run_in_threadpool(
            _signed_history, request, raw, _HISTORY_PATH,
            lambda ctx: history.create_conversation(ctx["conn"], ctx["owner"], payload,
                ctx["request_id"], ctx["trace_id"], folder=folder),
        )
        return history._send_success(receipt, 201 if receipt["disposition"] == "created" else 200)
    except _HISTORY_ERRORS as exc:
        return _history_error(exc)


@app.post("/v1/conversations/{conversation_id}/soft-delete")
async def session_soft_delete(conversation_id: str, request: Request):
    if not _CONVERSATION_ID.fullmatch(conversation_id):
        return _history_error(history.NotFound())
    if request.scope.get("query_string"):
        return _err(422, "INVALID_REQUEST")
    async for part in request.stream():
        if part:
            return _err(422, "INVALID_REQUEST")
    path = _HISTORY_PATH + b"/" + conversation_id.encode("ascii") + b"/soft-delete"
    try:
        _, deleted_at = await run_in_threadpool(
            _signed_history, request, b"", path,
            lambda ctx: soft_delete_conversation(ctx["conn"], ctx["owner"], conversation_id),
        )
        return JSONResponse({"deleted_at": deleted_at}, headers={"Cache-Control": "no-store"})
    except _HISTORY_ERRORS as exc:
        return _history_error(exc)


@app.get("/v1/folders")
def session_folders(request: Request):
    if request.scope.get("query_string"):
        return _err(422, "INVALID_REQUEST")
    return _signed_read(request, b"/v1/folders", lambda ctx: JSONResponse({
        "owner_user_id": ctx["owner"], "items": list_folders(ctx["conn"], ctx["owner"]),
    }))


@app.post("/v1/folders")
async def session_folder_mutation(request: Request):
    if request.scope.get("query_string"):
        return _err(422, "INVALID_REQUEST")
    try:
        payload, raw = await history._read_body(request, None, include_raw=True)
        action, ident, name = (payload.get(key) for key in ("action", "id", "name"))
        if action not in ("create", "rename", "delete"):
            return _err(422, "INVALID_REQUEST")
        if action == "create":
            if set(payload) != {"action", "name"}:
                return _err(422, "INVALID_REQUEST")
        elif (set(payload) != ({"action", "id", "name"} if action == "rename" else {"action", "id"})
              or not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident)):
            return _err(422, "INVALID_REQUEST")
        if action != "delete":
            name = name.strip() if isinstance(name, str) else ""
            if not 1 <= len(name) <= 120 or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in name):
                return _err(422, "INVALID_REQUEST")
        _, row = await run_in_threadpool(
            _signed_history, request, raw, b"/v1/folders",
            lambda ctx: mutate_folder(ctx["conn"], ctx["owner"], action, ident, name),
        )
        return JSONResponse(row, status_code=201 if action == "create" else 200)
    except _HISTORY_ERRORS as exc:
        return _history_error(exc)


@app.post("/v1/conversations/{conversation_id}/sidebar")
async def session_conversation_sidebar(conversation_id: str, request: Request):
    if not _CONVERSATION_ID.fullmatch(conversation_id):
        return _history_error(history.NotFound())
    if request.scope.get("query_string"):
        return _err(422, "INVALID_REQUEST")
    try:
        payload, raw = await history._read_body(request, None, include_raw=True)
        action, value = payload.get("action"), payload.get("value")
        valid = set(payload) == {"action", "value"} and (
            (action in ("pin", "archive") and type(value) is bool) or
            (action == "rename" and isinstance(value, str)) or
            (action == "move" and (value is None or isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value)))
        )
        if not valid:
            return _err(422, "INVALID_REQUEST")
        if action == "rename":
            value = value.strip()
            if not 1 <= len(value) <= 120 or "\x00" in value or any(
                    0xD800 <= ord(char) <= 0xDFFF for char in value):
                return _err(422, "INVALID_REQUEST")
        path = _HISTORY_PATH + b"/" + conversation_id.encode("ascii") + b"/sidebar"
        await run_in_threadpool(
            _signed_history, request, raw, path,
            lambda ctx: update_conversation_sidebar(ctx["conn"], ctx["owner"], conversation_id, action, value),
        )
        return JSONResponse({"updated": True}, headers={"Cache-Control": "no-store"})
    except _HISTORY_ERRORS as exc:
        return _history_error(exc)


@app.get("/v1/conversations/{conversation_id}/messages")
def session_messages(conversation_id: str, request: Request):
    if not _CONVERSATION_ID.fullmatch(conversation_id):
        return _history_error(history.NotFound())
    path = _HISTORY_PATH + b"/" + conversation_id.encode("ascii") + b"/messages"
    def read(ctx):
        response = history.messages(conversation_id, request, {**ctx, "signed_sidebar": True})
        service = _arvan_service()
        if service is None:
            return response
        document = json.loads(response.body)
        questions = [item["message_id"] for item in document["items"] if item["role"] == "user"]
        latest = latest_attempts_by_message(ctx["conn"], ctx["owner"], conversation_id, questions)
        try:
            saved = service.store.read(ctx["owner"], conversation_id, questions) if service.store else {}
        except sqlite3.Error:
            saved = {}
        answers = {}
        for message in questions:
            attempt = latest.get(message)
            stored = saved.get(message)
            if attempt and attempt["state"] == "cancelled":
                answers[message] = {"state":"CANCELLED","outcome":None,"claims":[]}
            elif (stored and (not attempt or stored[0] == attempt["id"]) and
                  (stored[1]["state"] != "UNKNOWN" or "failure" in stored[1])):
                answers[message] = stored[1]
            elif (attempt and attempt["state"] in ("failed", "attempt_unknown") and
                  (attempt["error_code"] or "").startswith("LIVE_")):
                answers[message] = public_terminal_result(attempt["error_code"])
        document["staging_live_answers"] = {
            message: _live_result_wire(result) for message, result in answers.items()
        }
        return JSONResponse(document)

    return _signed_read(request, path, read, coherent_read=True)


@app.get("/v1/message-requests/status")
def session_message_status(request: Request):
    return _signed_read(request, _STATUS_PATH,
                        lambda ctx: history.status(request, ctx), coherent_read=True)


def install_private_staging_auth(profile: PrivateStagingProfile, *, allow_account_keys=False) -> None:
    """Ops-only explicit injection; real BFF public key and DB roles required.

    No CI flags, injected headers, local fixture, or browser requests authorize
    a production trust profile. Peer verification MUST use trusted TLS state.
    Does not apply DB grants or enable paid Dispatch.
    """
    global _PRIVATE_STAGING_PROFILE, _PRIVATE_STAGING_VERIFIER
    if (not isinstance(profile, PrivateStagingProfile)
            or _PRIVATE_STAGING_PROFILE is not None
            or os.getenv("CI") == "true"
            or os.getenv("GITHUB_ACTIONS") == "true"):
        raise StagingConfigDenied()
    for operation in ("history", "revoke"):
        if not db_attributes_approved(
                psycopg.conninfo.conninfo_to_dict(profile.dsn(operation)),
                operation):
            raise StagingConfigDenied()
    verifier = BFFServiceVerifier(
        issuer=profile.issuer, audience=profile.audience,
        public_keys={profile.kid: profile.load_public_key()}, allow_account_keys=allow_account_keys)
    if (_SERVER_NO_DISPATCH_TASK is not None
            and _SERVER_NO_DISPATCH_TASK.profile.runner_file_sha256
                != profile.runner_sha256):
        raise StagingConfigDenied()
    _PRIVATE_STAGING_PROFILE = profile
    _PRIVATE_STAGING_VERIFIER = verifier


def install_server_no_dispatch_handler(handler: NoDispatchHandler) -> None:
    """Ops-controlled startup injection, not a client or env-controlled grant.

    The CI-only Auth/DSN guards are intentionally unchanged. A real staging
    ASGI deployment requires separately reviewed session trust/role profile.
    """
    if (not isinstance(handler, NoDispatchHandler)
            or (_PRIVATE_STAGING_PROFILE is not None
                and handler.profile.runner_file_sha256
                    != _PRIVATE_STAGING_PROFILE.runner_sha256)):
        raise PreflightDenied()
    global _SERVER_NO_DISPATCH_TASK
    _SERVER_NO_DISPATCH_TASK = handler


def install_ci_count_only_dispatch(stub: CountOnlyGatewayStub, reporter_dsn: str) -> None:
    """Test harness only; never installs a live network Gateway client.

    CI-only DB must independently provision Migration 011 and reporter role;
    it is never applied to staging here. No browser-controlled injection.
    """
    global _CI_CLAIM_STUB, _CI_DISPATCH_REPORTER_DSN
    if (os.getenv("CI") != "true" or os.getenv("GITHUB_ACTIONS") != "true"
            or os.getenv("API_RUNNER_EXECUTION_MODE") not in {
                "CLAIM_STUB_CI_ONLY", "INVITED_RESULT_STUB_CI_ONLY"}
            or _PRIVATE_STAGING_PROFILE is not None
            or _CI_CLAIM_STUB is not None
            or not isinstance(stub, CountOnlyGatewayStub)
            or not isinstance(reporter_dsn, str)):
        raise DispatchClaimDenied()
    attrs = psycopg.conninfo.conninfo_to_dict(reporter_dsn)
    if ((attrs.get("host"), attrs.get("port"), attrs.get("dbname"),
         attrs.get("user")) !=
            ("127.0.0.1", "5432", "history_ci", "history_dispatch_reporter")
            or set(attrs) - {"host", "port", "dbname", "user",
                             "password", "connect_timeout"}):
        raise DispatchClaimDenied()
    _CI_DISPATCH_REPORTER_DSN = reporter_dsn
    _CI_CLAIM_STUB = stub


def install_ci_invited_result_fixture(
    store: PrivateFixtureResultLedger, gateway: FixedInvitedGatewayStub,
    reporter_dsn: str,
) -> None:
    """CI fixture ONLY; never exposes or stores a real generated Answer."""
    global _CI_INVITED_RESULT_STORE
    if (os.getenv("CI") != "true" or os.getenv("GITHUB_ACTIONS") != "true"
            or os.getenv("API_RUNNER_EXECUTION_MODE") != "INVITED_RESULT_STUB_CI_ONLY"
            or _CI_INVITED_RESULT_STORE is not None
            or not isinstance(store, PrivateFixtureResultLedger)
            or not isinstance(gateway, FixedInvitedGatewayStub)):
        raise DispatchClaimDenied()
    install_ci_count_only_dispatch(gateway, reporter_dsn)
    _CI_INVITED_RESULT_STORE = store


def install_private_staging_no_dispatch(
    profile: PrivateStagingProfile, engine: PrivateStagingEngineConfig,
) -> None:
    """Only trusted Ops startup may call; service stays no-dispatch ONLY.

    First validate pinned C018 runner file/hash and shared private ledger.
    Then install the separately verified BFF/mTLS/DB profile atomically in
    process memory. Does not perform HTTP, SQL grants or engine execution.
    """
    if (os.getenv("API_RUNNER_EXECUTION_MODE") != "NO_DISPATCH_ONLY"
            or _PRIVATE_STAGING_PROFILE is not None
            or _SERVER_NO_DISPATCH_TASK is not None):
        raise StagingConfigDenied()
    handler = build_private_no_dispatch_handler(
        profile=profile, config=engine, environ=os.environ)
    install_private_staging_auth(profile)
    install_server_no_dispatch_handler(handler)


@app.get("/v1/message-requests/engine-status")
def session_engine_status(request: Request):
    """Separate authenticated technical status; NEVER a Product Answer.

    BFF must sign exact new path/query/body, same verified session+Owner,
    and use the same original status query keys as product.v1 Status.
    """
    def read(ctx):
        if _SERVER_NO_DISPATCH_TASK is None:
            raise PreflightDenied()
        query = history._query(request, "message_request_status_query")
        doc = history.read_status(
            ctx["conn"], ctx["owner"], query, ctx["request_id"], ctx["trace_id"],
            session_transaction=True)
        if doc["owner_user_id"] != ctx["owner"]:
            raise TrustRejected()
        attempt_id = doc["attempt_id"]
        data = (_SERVER_NO_DISPATCH_TASK.read(ctx["owner"], attempt_id)
                if attempt_id else {
                    "state": "NOT_STARTED", "top10_count": None,
                    "generation_calls": None, "question_hash_match": None})
        return JSONResponse(status_code=200, content={
            "kind": "no_dispatch_execution_status",
            "contract_version": "api.no_dispatch_status.v1",
            "request_id": doc["request_id"],
            "trace_id": doc["trace_id"],
            "attempt_id": attempt_id,
            "attempt_trace_id": doc["attempt_trace_id"],
            "product_status": doc["status"],
            "preflight_state": data["state"],
            "question_sha256_matches": data["question_hash_match"],
            "top10_count": data["top10_count"],
            "generation_calls": data["generation_calls"],
            "dispatch_performed": False,
            "answer": None,
        }, headers={"Cache-Control": "no-store"})
    return _signed_read(request, _ENGINE_STATUS_PATH, read, coherent_read=True)


@app.get("/v1/message-requests/retrieved-sources")
def session_retrieved_sources(request: Request):
    """Same signed status correlators, OWNER-scoped immutable C018 evidence.

    Does no Runner execution, no reservations, no Gateway, no History T3.
    Source ID is an observation and no locator is VERIFIED until ENGINE's
    independently reviewed member_locators schema/authorization is supplied.
    """
    def read(ctx):
        if _SERVER_NO_DISPATCH_TASK is None:
            raise PreflightDenied()
        query = history._query(request, "message_request_status_query")
        doc = history.read_status(
            ctx["conn"], ctx["owner"], query, ctx["request_id"], ctx["trace_id"],
            session_transaction=True)
        if doc["owner_user_id"] != ctx["owner"]:
            raise TrustRejected()
        attempt_id = doc["attempt_id"]
        attempt_trace = doc["attempt_trace_id"]
        receipt = (_SERVER_NO_DISPATCH_TASK.read_sources(
            ctx["owner"], attempt_id, attempt_trace)
            if attempt_id is not None and attempt_trace is not None else None)
        if receipt is None:
            # Never fill an absent/failed/unknown source receipt with an
            # archived Q2 row or a browser-supplied source.
            receipt = {
                "kind": "retrieved_sources",
                "contract_version": SOURCES_CONTRACT,
                "attempt_id": attempt_id,
                "attempt_trace_id": attempt_trace,
                "retrieval_state": "NOT_AVAILABLE",
                "engine_sha256": ENGINE_SHA256,
                "chunks_sha256": CHUNKS_SHA256,
                "generation_calls": None,
                "rows": [],
            }
        if (receipt.get("chunks_sha256") != CHUNKS_SHA256
                or receipt.get("engine_sha256") != ENGINE_SHA256):
            raise PreflightDenied()
        return JSONResponse(status_code=200, content=receipt,
                            headers={"Cache-Control": "no-store"})
    return _signed_read(
        request, _RETRIEVED_SOURCES_PATH, read, coherent_read=True)


@app.get("/v1/message-requests/claim-test-status")
def session_claim_test_status(request: Request):
    """Disposable signed HTTP diagnostic only; NOT a Foundation staging DTO."""
    def read(ctx):
        if (_CI_CLAIM_STUB is None or
                os.getenv("API_RUNNER_EXECUTION_MODE") != "CLAIM_STUB_CI_ONLY"):
            raise DispatchClaimDenied()
        query = history._query(request, "message_request_status_query")
        doc = history.read_status(
            ctx["conn"], ctx["owner"], query, ctx["request_id"], ctx["trace_id"],
            session_transaction=True)
        data = owner_scoped_claim_status(ctx["conn"], ctx["owner"], doc)
        if data is None:
            raise history.NotFound()
        return JSONResponse(status_code=200, content={
            "kind": "claim_test_status",
            "contract_version": "api.claim_stub_diagnostic.v0",
            "product_status": doc["status"],
            "dispatch_state": data["dispatch_state"],
            "attempt_id": doc["attempt_id"],
            "attempt_trace_id": doc["attempt_trace_id"],
            "answer": None,
        }, headers={"Cache-Control": "no-store"})
    return _signed_read(request, _CLAIM_TEST_STATUS_PATH, read, coherent_read=True)


def _invited_binding_from_status(ctx, doc):
    return InvitedBinding(
        owner_user_id=ctx["owner"],
        session_ref_sha256=ctx["session_ref_sha256"],
        session_epoch=ctx["session_epoch"],
        session_generation=ctx["session_generation"],
        requested_conversation_id=doc["requested_conversation_id"],
        resolved_conversation_id=doc["resolved_conversation_id"],
        client_message_id=doc["client_message_id"],
        idempotency_key=doc["idempotency_key"],
        attempt_id=doc["attempt_id"],
        attempt_request_id=doc["attempt_request_id"],
        attempt_trace_id=doc["attempt_trace_id"],
    )


@app.get("/v1/message-requests/invited-live-result")
def session_invited_live_result(request: Request):
    """CI-fixture-only staging DTO; 005/004 signed and 100% read-only.

    Every GET independently rechecks the actual authenticated Product session
    and reads the original persisted owner/Conversation/T2 Attempt.
    No Gateway, Runner, Claim, second T1/T2, T3 or answer-history write.
    """
    def read(ctx):
        if (_CI_INVITED_RESULT_STORE is None
                or os.getenv("CI") != "true"
                or os.getenv("GITHUB_ACTIONS") != "true"
                or os.getenv("API_RUNNER_EXECUTION_MODE")
                    != "INVITED_RESULT_STUB_CI_ONLY"
                or _PRIVATE_STAGING_PROFILE is not None):
            raise DispatchClaimDenied()
        query = history._query(request, "message_request_status_query")
        doc = history.read_status(
            ctx["conn"], ctx["owner"], query, ctx["request_id"], ctx["trace_id"],
            session_transaction=True)
        if doc["owner_user_id"] != ctx["owner"]:
            raise TrustRejected()
        if doc["status"] == "answer_committed":
            # This route MUST NOT represent a Product Answer as provisional.
            raise DispatchClaimDenied()
        item = None
        if doc["attempt_id"] is not None:
            binding = _invited_binding_from_status(ctx, doc)
            item = _CI_INVITED_RESULT_STORE.read(binding)
        if item is None:
            if doc["attempt_id"] is not None:
                claim = owner_scoped_claim_status(ctx["conn"], ctx["owner"], doc)
                if claim is None:
                    raise history.NotFound()
                # An existing claimed T2 with NO result receipt after Commit
                # is AMBIGUOUS, never a prompt to execute the producer again.
                state = "UNKNOWN"
            else:
                state = "PENDING"
            item = {"result_status": state, "answer": None,
                    "retention_expires_at": None}
        if doc["status"] in ("attempt_unknown", "failed", "cancelled"):
            item["result_status"] = (
                "UNKNOWN" if doc["status"] == "attempt_unknown" else "FAILED")
            item["answer"] = None
        # No real Gateway/Answer provenance or product.v1 History row.
        result_document = {
            "kind": "invited_live_result",
            "contract_version": INVITED_RESULT_VERSION,
            "result_status": item["result_status"],
            "owner_user_id": ctx["owner"],
            "requested_conversation_id": doc["requested_conversation_id"],
            "resolved_conversation_id": doc["resolved_conversation_id"],
            "client_message_id": doc["client_message_id"],
            "idempotency_key": doc["idempotency_key"],
            "attempt_id": doc["attempt_id"],
            "attempt_request_id": doc["attempt_request_id"],
            "attempt_trace_id": doc["attempt_trace_id"],
            "request_id": doc["request_id"],
            "trace_id": doc["trace_id"],
            "retention_expires_at_unix": item["retention_expires_at"],
            "consent_scope": "CI_FIXTURE_ONLY",
            "provenance": {
                "state": "UNVERIFIED_STAGING",
                "origin": "FIXED_GATEWAY_STUB",
                "product_live_verified": False,
                "warning": INVITED_WARNING,
            },
            "answer": item["answer"] if item["result_status"] == "READY" else None,
        }
        validate_ci_invited_result(result_document)
        return JSONResponse(status_code=200, content=result_document,
                            headers={"Cache-Control": "no-store"})
    return _signed_read(request, _INVITED_RESULT_PATH, read, coherent_read=True)


def _run_fixture_send(request, raw_body, payload):
    def reserve(ctx):
        conn, owner = ctx["conn"], ctx["owner"]
        receipt = history.send_t1(conn, owner, payload, ctx["request_id"], ctx["trace_id"])
        if receipt["disposition"] == "replayed":
            return receipt, None
        attempt = start_t2(conn, owner, payload["requested_conversation_id"],
                           payload["client_message_id"], payload["idempotency_key"],
                           history.uid(), ctx["trace_id"])
        return receipt, attempt

    proof, (receipt, attempt) = _signed_history(request, raw_body, _SEND_PATH, reserve)
    if attempt is None:
        return history._send_success(receipt, 200)

    # T1 and T2 committed together under admission. No PostgreSQL connection
    # or session lock is held during this call. Only the question crosses it.
    failure = None
    try:
        answer = answer_from_fixture(payload["question"])
        answer.update(answer_id=attempt["reserved_answer_id"],
                      conversation_id=receipt["resolved_conversation_id"],
                      message_id=history.uid(),
                      request_id=attempt["attempt_request_id"],
                      trace_id=attempt["attempt_trace_id"])
        history.check_wire(answer, "answer")
        # JSON Schema cannot express Claim↔Citation reciprocal ID references.
        # This adds structural integrity to CI fixture T3, never LIVE evidence.
        inspect_answer_citation_graph(answer)
        if answer["provenance"]["origin"] != "SYNTHETIC":
            raise ValueError("FIXTURE_PROVENANCE_REQUIRED")
    except TimeoutError:
        failure = (504, "PROVIDER_TIMEOUT")
    except (OSError, ValueError, ValidationError, StopIteration,
            CitationGraphDenied):
        failure = (502, "PROVIDER_REQUEST_FAILED")

    with _conn("history") as conn, conn.transaction():
        # This is a continuation of an already admitted request. Consume its
        # JTI only once, but fence the exact same session again before T3.
        if auth_session.admit_session_fenced(
            conn, proof.session_ref, proof.owner_id, proof.epoch, proof.generation,
        ) is not True:
            raise TrustRejected()
        if failure:
            status, code = failure
            mark_attempt(conn, proof.owner_id, attempt["id"], "failed", code)
        else:
            finalize_t3(conn, proof.owner_id, attempt["id"], answer, answer["answer_text"])

    if failure:
        return history._safe_error(
            status, code, "technical", "Fixture execution failed.",
            request_id=attempt["attempt_request_id"],
            trace_id=attempt["attempt_trace_id"],
        )
    return history._send_success(receipt, 202)


def _run_server_no_dispatch_send(request, raw_body, payload, background_tasks):
    """Signed #52 T1 -> T2 COMMIT, promptly 202, read-only async Runner.

    No T3, no user-selected Runner/Owner. Exact Runner handler is missing
    until reviewed CLI/schema and DB dispatch authority are supplied.
    """
    if _SERVER_NO_DISPATCH_TASK is None:
        return history._safe_error(
            503, "ENGINE_NOT_CONFIGURED", "technical",
            "History unavailable.")

    accepted_owner = {"id": None}
    handler = _SERVER_NO_DISPATCH_TASK

    def committed_operation():
        def reserve(ctx):
            conn, owner = ctx["conn"], ctx["owner"]
            receipt = history.send_t1(
                conn, owner, payload, ctx["request_id"], ctx["trace_id"])
            if receipt["disposition"] == "replayed":
                return receipt, None
            attempt = start_t2(
                conn, owner, payload["requested_conversation_id"],
                payload["client_message_id"], payload["idempotency_key"],
                history.uid(), ctx["trace_id"])
            return receipt, attempt

        # _signed_history's outer transaction must EXIT and COMMIT before
        # this function returns to prepare_post_commit_no_dispatch.
        proof, value = _signed_history(request, raw_body, _SEND_PATH, reserve)
        accepted_owner["id"] = proof.owner_id
        return value

    def enqueue(binding, question):
        # A durable, per-Owner single-host operational reservation is written
        # only AFTER PG COMMIT. Even if process crashes, retries cannot
        # automatically re-run the engine (they replay #52 send receipt).
        owner = accepted_owner["id"]
        if handler.reserve(owner, binding):
            background_tasks.add_task(handler, owner, binding, question)

    receipt, stage = prepare_post_commit_no_dispatch(
        committed_operation, enqueue, payload["question"])
    return history._send_success(receipt, 200 if stage.is_replay else 202)


def _report_ci_dispatch_unknown(permit, reason):
    """Only CI reporter role; failure never authorizes a second send."""
    if _CI_DISPATCH_REPORTER_DSN is None:
        return False
    try:
        with psycopg.connect(
            _CI_DISPATCH_REPORTER_DSN, autocommit=True, row_factory=dict_row,
            connect_timeout=5,
        ) as conn:
            role = conn.execute(
                "SELECT rolname,rolsuper,rolbypassrls FROM pg_roles "
                "WHERE rolname=current_user").fetchone()
            if (role is None or role["rolname"] != "history_dispatch_reporter"
                    or role["rolsuper"] or role["rolbypassrls"]):
                return False
            return flag_reporter_unknown(conn, permit, reason)
    except (psycopg.Error, RuntimeError, OSError, DispatchClaimDenied):
        return False


def _invoke_ci_count_only_gateway(permit, question, invited_binding=None):
    """Post-commit stub call, max ONE; optional immutable synthetic result."""
    try:
        result = _CI_CLAIM_STUB(permit, question)
        if invited_binding is not None:
            if (_CI_INVITED_RESULT_STORE is None
                    or not _CI_INVITED_RESULT_STORE.ready(invited_binding, result)):
                raise DispatchClaimDenied()
    except TimeoutError:
        if invited_binding is not None and _CI_INVITED_RESULT_STORE is not None:
            _CI_INVITED_RESULT_STORE.unknown(invited_binding)
        _report_ci_dispatch_unknown(permit, "TIMEOUT")
    except ConnectionError:
        if invited_binding is not None and _CI_INVITED_RESULT_STORE is not None:
            _CI_INVITED_RESULT_STORE.unknown(invited_binding)
        _report_ci_dispatch_unknown(permit, "LOST_RESPONSE")
    except (DispatchClaimDenied, sqlite3.Error, ValueError):
        if invited_binding is not None and _CI_INVITED_RESULT_STORE is not None:
            _CI_INVITED_RESULT_STORE.unknown(invited_binding)
    # A process crash cannot reuse the consumed Claim, even if report is lost.


def _run_ci_claim_send(request, raw_body, payload, background_tasks):
    """Signed 005/004 T1→T2→011 Claim outer COMMIT before counted stub."""
    mode = os.getenv("API_RUNNER_EXECUTION_MODE")
    if (_CI_CLAIM_STUB is None
            or os.getenv("CI") != "true"
            or os.getenv("GITHUB_ACTIONS") != "true"
            or mode not in {"CLAIM_STUB_CI_ONLY", "INVITED_RESULT_STUB_CI_ONLY"}
            or _PRIVATE_STAGING_PROFILE is not None
            or (mode == "INVITED_RESULT_STUB_CI_ONLY"
                and (_CI_INVITED_RESULT_STORE is None
                     or not isinstance(_CI_CLAIM_STUB, FixedInvitedGatewayStub)))):
        return history._safe_error(
            503, "ENGINE_NOT_CONFIGURED", "technical", "History unavailable.")

    accepted = {"binding": None}

    def committed_operation():
        def reserve(ctx):
            conn, owner = ctx["conn"], ctx["owner"]
            receipt = history.send_t1(
                conn, owner, payload, ctx["request_id"], ctx["trace_id"])
            if receipt["disposition"] == "replayed":
                return receipt, None
            attempt = start_t2(
                conn, owner, payload["requested_conversation_id"],
                payload["client_message_id"], payload["idempotency_key"],
                history.uid(), ctx["trace_id"])
            # DB #56 Migration 011, same 005/004 outer transaction.
            permit = claim_within_signed_t2(conn, owner, attempt)
            if mode == "INVITED_RESULT_STUB_CI_ONLY":
                accepted["binding"] = _invited_binding_from_status(ctx, {
                    **receipt,
                    "attempt_id": attempt["id"],
                    "attempt_request_id": attempt["attempt_request_id"],
                    "attempt_trace_id": attempt["attempt_trace_id"],
                })
            return receipt, permit
        # The original protected_transaction EXIT/COMMIT must succeed first.
        _, value = _signed_history(request, raw_body, _SEND_PATH, reserve)
        return value

    def enqueue(permit, question):
        binding = accepted["binding"]
        if mode == "INVITED_RESULT_STUB_CI_ONLY":
            if binding is None or not _CI_INVITED_RESULT_STORE.reserve(binding):
                raise DispatchClaimDenied()
        background_tasks.add_task(
            _invoke_ci_count_only_gateway, permit, question, binding)

    receipt, created = after_definitive_commit(
        committed_operation, enqueue, payload["question"])
    return history._send_success(receipt, 202 if created else 200)


def _arvan_service():
    if (os.getenv("API_RUNNER_EXECUTION_MODE") == "LIVE_DISPATCH"
            and _PRIVATE_STAGING_PROFILE is not None
            and os.getenv("CI") != "true" and os.getenv("GITHUB_ACTIONS") != "true"):
        return _ARVAN_LIVE_DISPATCH
    return None


@app.get("/v1/daily-quota")
def session_daily_quota(request: Request):
    def read(ctx):
        service = _arvan_service()
        if service is None or service.quota is None or request.scope.get("query_string"):
            raise history.NotFound()
        return JSONResponse(service.quota.read(ctx["owner"], ctx["account_keys"]))

    return _signed_read(request, b"/v1/daily-quota", read)


def _recent_arvan_turns(conn, service, owner, conversation):
    if not conversation or not service.store:
        return ()
    eligible = service.store.answered_messages(owner, conversation)
    if not eligible:
        return ()
    # This is inside the same signed owner transaction as T1/T2. Match
    # the actual, still-visible user messages and order by their chronology.
    rows = conn.execute("""SELECT id,body FROM history_l1.messages
         WHERE owner_id=%s AND conversation_id=%s AND role='user' AND id=ANY(%s)
         ORDER BY created_at DESC,id DESC LIMIT 10""", (owner, conversation, eligible)).fetchall()
    completed = service.history(owner, conversation, [row["id"] for row in rows])
    return tuple({"question": row["body"][:400],
                  "answer": " ".join(c["text"] for c in completed[row["id"]]["claims"])[:400]}
                 for row in reversed(rows) if row["id"] in completed)


def _record_arvan_error(proof, attempt_id, state, reason):
    # A background continuation must re-admit the exact signed session.
    # Never use a caller-selected owner or bypass RLS for asynchronous writes.
    with _conn("history") as conn, conn.transaction():
        if not auth_session.admit_session_fenced(
            conn, proof.session_ref, proof.owner_id, proof.epoch, proof.generation,
        ):
            return False
        mark_attempt(conn, proof.owner_id, attempt_id, state, reason)
        return True


def _run_arvan_send(request, raw_body, payload, retry_message=None):
    service = _arvan_service()
    if service is None or not 1 <= len(payload["question"].strip()) <= 2000:
        raise DispatchClaimDenied()
    proof = None
    admitted_owner = None
    queued = False
    billing_enabled = False
    financial_gate_enabled = False
    binding = None
    message_id = None
    turns = ()

    def committed_operation():
        nonlocal proof
        def reserve(ctx):
            nonlocal admitted_owner, binding, message_id, turns, billing_enabled, financial_gate_enabled
            owner = ctx["owner"]
            slot = (owner, payload["requested_conversation_id"] or payload["client_message_id"])
            if not service.reserve_slot(slot):
                service.record_busy(ctx["request_id"])
                raise history.ApiFailure(503, "ENGINE_BUSY", "technical")
            admitted_owner = slot
            conn = ctx["conn"]
            prior = None
            if retry_message:
                thread = payload["requested_conversation_id"]
                prior = latest_attempts_by_message(conn, owner, thread, [retry_message]).get(retry_message)
            receipt = history.send_t1(
                conn, owner, payload, ctx["request_id"], ctx["trace_id"],
                **({"retry_message": retry_message} if retry_message else {}))
            if receipt["disposition"] == "replayed":
                return receipt, None
            if retry_message:
                if prior is None:
                    raise history.NotFound("NOT_FOUND")
                if prior["state"] not in ("failed", "attempt_unknown"):
                    raise history.Conflict("ATTEMPT_NOT_RETRYABLE")
                saved = service.store.read(owner, thread, [retry_message]).get(retry_message)
                if saved and saved[0] == prior["id"] and saved[1]["state"] == "READY":
                    raise history.Conflict("ATTEMPT_NOT_RETRYABLE")
            message_id = receipt["message_id"]
            attempt = start_t2(
                conn, owner, payload["requested_conversation_id"],
                payload["client_message_id"], payload["idempotency_key"],
                history.uid(), ctx["trace_id"])
            permit = claim_within_signed_t2(conn, owner, attempt)
            if is_follow_up(payload["question"]):
                turns = _recent_arvan_turns(conn, service, owner, payload["requested_conversation_id"])
            binding = _invited_binding_from_status(ctx, {
                **receipt, "attempt_id": attempt["id"],
                "attempt_request_id": attempt["attempt_request_id"],
                "attempt_trace_id": attempt["attempt_trace_id"],
            })
            billing_enabled = billing_service.reserve_chat_question(conn, message_id)
            financial_gate_enabled = conn.execute(
                "SELECT to_regclass('coach_l1.coach_turn_receipts') IS NOT NULL AS ready").fetchone()["ready"]
            if service.quota is not None:
                service.quota.reserve(owner, ctx["account_keys"], payload)
            return receipt, permit
        proof, value = _signed_history(request, raw_body, _SEND_PATH, reserve)
        return value

    def record_result(result, reason):
        _knowledge_gap_hook.capture(result, payload["question"])
        if result["state"] == "READY":
            # Staging text has no verified Product provenance. Preserve the
            # current staging SQLite projection rather than creating a T3.
            return
        reviewed = result["state"] == "REVIEW_REQUIRED"
        reason = "LIVE_REVIEW_REQUIRED" if reviewed else reason
        try:
            if not _record_arvan_error(
                proof, binding.attempt_id, "failed" if reviewed else "attempt_unknown", reason
            ):
                return
        except (psycopg.Error, history.Conflict, history.NotFound, RuntimeError):
            logging.getLogger(__name__).warning("ARVAN_ATTEMPT_STATUS_WRITE_DENIED")
            return
        try:
            service.store.save(binding, message_id, user_live_result(result), {"failure_code": reason})
        except (sqlite3.Error, AttributeError):
            # PG status remains durable when the staging result store is down.
            logging.getLogger(__name__).warning("ARVAN_TERMINAL_RESULT_WRITE_DENIED")

    def apply_financial_gate(decision):
        from src.phase4.orchestrator.cleo import financial_gate_for_message
        with _conn("history") as conn, conn.transaction():
            if not auth_session.admit_session_fenced(
                    conn, proof.session_ref, proof.owner_id, proof.epoch, proof.generation):
                raise TrustRejected()
            return financial_gate_for_message(conn, proof.owner_id, binding.resolved_conversation_id,
                                              message_id, payload["question"], decision)

    def enqueue(permit, question):
        nonlocal queued
        from contextlib import contextmanager
        from src.phase4.billing.meter import TokenUsageMeter, meter_context

        @contextmanager
        def meter_connection():
            with _conn("history") as conn, conn.transaction():
                conn.execute("SELECT set_config('app.owner_id',%s,true)", (proof.owner_id,))
                yield conn

        meter = TokenUsageMeter(meter_connection, binding.attempt_id) if billing_enabled else None
        with meter_context(meter):
            service.enqueue(permit, binding, question, message_id, turns, on_complete=record_result,
                            slot=admitted_owner, presentation_loader=_assessment_chat_presentation,
                            financial_gate=apply_financial_gate if financial_gate_enabled else None)
        queued = True

    try:
        receipt, created = after_definitive_commit(
            committed_operation, enqueue, payload["question"])
        return history._send_success(receipt, 202 if created else 200)
    finally:
        if admitted_owner is not None and not queued:
            service.release_slot(admitted_owner)


@app.post("/v1/message-requests/cancel")
async def session_cancel_message(request: Request):
    async for part in request.stream():
        if part:
            return _err(422, "INVALID_REQUEST")

    def cancel(ctx):
        service = _arvan_service()
        if service is None:
            raise history.NotFound()
        query = history._query(request, "message_request_status_query")
        doc = history.read_status(ctx["conn"], ctx["owner"], query,
                                  ctx["request_id"], ctx["trace_id"], session_transaction=True)
        if not doc["attempt_id"]:
            raise history.NotFound()
        if doc["status"] != "cancelled":
            mark_attempt(ctx["conn"], ctx["owner"], doc["attempt_id"], "cancelled")
        return service, _invited_binding_from_status(ctx, doc), doc["message_id"]

    try:
        _, (service, binding, message_id) = await run_in_threadpool(
            _signed_history, request, b"", b"/v1/message-requests/cancel", cancel)
        service.cancel(binding)
        return JSONResponse({"message_id": message_id}, headers={"Cache-Control": "no-store"})
    except _HISTORY_ERRORS as exc:
        return _history_error(exc)


@app.get("/v1/message-requests/live-result")
def session_arvan_live_result(request: Request):
    def read(ctx):
        service = _arvan_service()
        if service is None:
            raise DispatchClaimDenied()
        query = history._query(request, "message_request_status_query")
        doc = history.read_status(
            ctx["conn"], ctx["owner"], query, ctx["request_id"], ctx["trace_id"],
            session_transaction=True, include_terminal_code=True)
        if doc["owner_user_id"] != ctx["owner"]:
            raise TrustRejected()
        if doc["attempt_id"] is None or doc["status"] not in {"attempt_pending", "attempt_unknown", "failed"}:
            raise history.NotFound()
        result = service.read(_invited_binding_from_status(ctx, doc), doc["message_id"],
                              terminal_code=doc["terminal_code"])
        if (doc["status"] == "attempt_pending" and result["state"] in {"UNKNOWN", "REVIEW_REQUIRED"}
                and result.get("failure") != "TIMEOUT"):
            # Between T2 committing and the dispatcher publishing its state,
            # a lookup miss or an in-memory error may precede the durable
            # terminal status that allows the user to retry.
            result = {"state": "PENDING", "outcome": None, "claims": []}
        if result.get("failure") == "PLAN_QUOTA_EXCEEDED" and doc["status"] != "attempt_pending":
            return JSONResponse({"code": "PLAN_QUOTA_EXCEEDED"}, 429,
                                headers={"X-Chat-Error-Code": "QUOTA_OR_SESSION_EXPIRED"})
        return JSONResponse({
            "kind": "arvan_staging_live_result",
            "contract_version": "staging.arvan_live_result.v1",
            "attempt_id": doc["attempt_id"],
            "attempt_trace_id": doc["attempt_trace_id"],
            **_live_result_wire(result),
        })
    return _signed_read(request, _ARVAN_RESULT_PATH, read, coherent_read=True)


@app.post("/v1/messages")
async def session_send_message(request: Request, background_tasks: BackgroundTasks):
    try:
        # Check trusted transport before consuming/decoding any user question.
        # BFF assertion headers alone are not mTLS peer evidence.
        if (_PRIVATE_STAGING_PROFILE is not None
                and not _PRIVATE_STAGING_PROFILE.allowed_peer(request.scope)):
            raise TrustRejected()
        raw_query = request.scope.get("query_string", b"")
        retry = re.fullmatch(rb"retry=([A-Za-z0-9_-]{1,64})", raw_query)
        if (raw_query and not retry) or len(request.headers.getlist("content-length")) > 1:
            raise history.ApiFailure(422, "INVALID_REQUEST", "validation")
        payload, raw_body = await history._read_body(
            request, "send_message_request", include_raw=True)
        if retry and (not payload["requested_conversation_id"] or
                      os.getenv("API_RUNNER_EXECUTION_MODE") != "LIVE_DISPATCH"):
            raise history.ApiFailure(422, "INVALID_REQUEST", "validation")
        if os.getenv("API_RUNNER_EXECUTION_MODE") == "LIVE_DISPATCH":
            response = await run_in_threadpool(_run_arvan_send, request, raw_body, payload,
                                               retry[1].decode("ascii") if retry else None)
        elif (_PRIVATE_STAGING_PROFILE is not None
                and os.getenv("API_RUNNER_EXECUTION_MODE") != "NO_DISPATCH_ONLY"):
            # Never execute synthetic fixture inside private staging.
            response = history._safe_error(
                503, "ENGINE_NOT_CONFIGURED", "technical", "History unavailable.")
        elif os.getenv("API_RUNNER_EXECUTION_MODE") in {
                "CLAIM_STUB_CI_ONLY", "INVITED_RESULT_STUB_CI_ONLY"}:
            response = await run_in_threadpool(
                _run_ci_claim_send,
                request, raw_body, payload, background_tasks)
        elif os.getenv("API_RUNNER_EXECUTION_MODE") == "NO_DISPATCH_ONLY":
            # Server-only feature gate, not browser-supplied. Without an
            # approved handler this returns 503 BEFORE any DB write.
            response = await run_in_threadpool(
                _run_server_no_dispatch_send,
                request, raw_body, payload, background_tasks)
        else:
            response = await run_in_threadpool(
                _run_fixture_send, request, raw_body, payload)
    except billing_service.PlanQuotaExceeded as exc:
        response = JSONResponse({"code": exc.code, "usage": exc.details}, status_code=429,
                                headers={"X-Chat-Error-Code": "QUOTA_OR_SESSION_EXPIRED"})
    except QuotaExceeded as exc:
        response = JSONResponse({"code": "DAILY_QUOTA_EXCEEDED", "daily_quota": exc.quota},
                                status_code=429,
                                headers={"X-Chat-Error-Code": "QUOTA_OR_SESSION_EXPIRED"})
    except PreflightDenied:
        response = history._safe_error(
            503, "ENGINE_NOT_CONFIGURED", "technical", "History unavailable.")
    except _HISTORY_ERRORS as exc:
        response = _history_error(exc)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/internal/auth/session/v1/revoke-one")
async def session_revoke_one(request: Request):
    """Same-session signed, replay fenced, real restricted-role 003 revoke.

    There is NO anonymous owner selector or bootstrap-before-session authority.
    A successful response is produced strictly AFTER PostgreSQL COMMIT. An
    ambiguous connection/COMMIT response never becomes success.
    """
    try:
        # Revoke is as sensitive as History. Require trusted TLS peer identity
        # at the route too, before reading a token or opening an Auth DB role.
        # Forwarded headers are never transport evidence.
        if (_PRIVATE_STAGING_PROFILE is not None
                and not _PRIVATE_STAGING_PROFILE.allowed_peer(request.scope)):
            raise TrustRejected()
        if (request.scope.get("raw_path") != _REVOKE_PATH
                or request.scope.get("query_string") != b""
                or request.headers.get("content-type", "").split(";")[0] != "application/json"
                or len(request.headers.getlist("content-length")) > 1):
            return _err(422, "INVALID_REQUEST")
        chunks = []
        total = 0
        async for part in request.stream():
            total += len(part)
            if total > 512:
                return _err(413, "REQUEST_TOO_LARGE")
            chunks.append(part)
        raw = b"".join(chunks)
        if request.headers.get("content-length") is not None:
            value = request.headers["content-length"]
            if not value.isdecimal() or int(value) != len(raw):
                return _err(422, "INVALID_REQUEST")
        def no_duplicates(pairs):
            x = {}
            for key, value in pairs:
                if key in x:
                    raise ValueError()
                x[key] = value
            return x
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicates)
        if (not isinstance(payload, dict) or set(payload) != {"operation_id"}
                or not isinstance(payload["operation_id"], str)
                or not _UUID.fullmatch(payload["operation_id"])):
            return _err(422, "INVALID_REQUEST")
        token = assertion_from_asgi_headers(request.scope)
        method, path, query, body = wire_request(request.scope, raw)
        verifier = _config()
        verified = verifier.verify(token, method=method, raw_path=path,
                                   raw_query=query, raw_body=body)
        with _conn("revoke") as conn:
            with protected_transaction(
                conn, verifier=verifier, replay_store=_REPLAY,
                compact_assertion=token, method=method, raw_path=path,
                raw_query=query, body=body,
            ) as owner:
                if owner != verified.owner_id:
                    raise TrustRejected()
                # 003 runs Owner->Session locks, with the outer transaction
                # remaining live until COMMIT acknowledgment; no separate
                # pre-check detached from this exact signed session.
                if auth_session.revoke_one(
                    conn, verified.session_ref, verified.epoch) is not True:
                    raise TrustRejected()
            return JSONResponse(status_code=200,
                content={"state": "REVOKED_COMMITTED",
                         "operation_id": payload["operation_id"]},
                headers={"Cache-Control": "no-store"})
    except DeviceSessionRejected:
        response = _err(401, "AUTH_DENIED")
        response.headers["X-Product-Session-Invalid"] = "1"
        return response
    except TrustRejected:
        return _err(401, "AUTH_DENIED")
    except AdmissionSerializationUnavailable:
        # No committed revoke is proven by a failed/unknown DB transaction.
        return _err(503, "REVOKE_OUTCOME_UNKNOWN")
    except (json.JSONDecodeError, UnicodeError, ValueError, KeyError):
        return _err(422, "INVALID_REQUEST")
    except (psycopg.Error, RuntimeError, OSError, TypeError):
        return _err(503, "REVOKE_OUTCOME_UNKNOWN")


_SESSION_DEVICES_PATH = b"/v1/session-devices"
_DEVICE_TARGET = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")


def _session_devices(ctx, action, *, target=None, ip=None, device=None, browser=None, idp=None, idp_available=False):
    row = ctx["conn"].execute("""SELECT auth_l1.manage_session_devices(
      %s,%s,%s,%s,%s,%s::uuid,%s::inet,%s,%s,%s::text,%s) AS result""", (
        ctx["owner"], ctx["session_ref_sha256"], ctx["session_epoch"],
        ctx["session_generation"], action, target, ip, device, browser, idp, idp_available,
    )).fetchone()
    result = row["result"]
    if result is None:
        raise DeviceSessionRejected()
    if action == "revoke" and not (result.get("revoked") or result.get("idp_sessions") or result.get("idp_unavailable")):
        # Another owner's ID, a stale ID and the current ID are indistinguishable.
        raise history.NotFound()
    return result


@app.get("/v1/session-devices")
def session_devices_list(request: Request):
    if request.scope.get("query_string"):
        return _err(422, "INVALID_REQUEST")
    return _signed_read(request, _SESSION_DEVICES_PATH,
                        lambda ctx: JSONResponse({"sessions": _session_devices(ctx, "list")}))


@app.post("/v1/session-devices")
async def session_devices_mutate(request: Request):
    if request.scope.get("query_string") or request.headers.get("content-type", "").split(";")[0] != "application/json":
        return _err(422, "INVALID_REQUEST")
    payload = bytearray()
    async for part in request.stream():
        if len(payload) + len(part) > 1024:
            return _err(413, "REQUEST_TOO_LARGE")
        payload.extend(part)
    try:
        doc = json.loads(payload)
        if not isinstance(doc, dict):
            raise ValueError()
        action = doc.get("action")
        fields = {}
        if action == "register" and set(doc) == {"action", "ip", "device", "browser", "idp"}:
            fields["ip"] = str(ipaddress.ip_address(doc["ip"])) if doc["ip"] is not None else None
            if (doc["device"] not in ("desktop", "mobile", "tablet", "unknown")
                    or doc["browser"] not in ("Chrome", "Firefox", "Safari", "Edge", "unknown")
                    or (doc["idp"] is not None and not valid_idp_session_id(doc["idp"]))):
                raise ValueError()
            fields.update(device=doc["device"], browser=doc["browser"], idp=doc["idp"])
        elif action == "revoke" and set(doc) == {"action", "target"} and _DEVICE_TARGET.fullmatch(doc["target"]):
            fields["target"] = doc["target"]
        elif action != "revoke_others" or set(doc) != {"action"}:
            raise ValueError()
    except (ValueError, TypeError, UnicodeError):
        return _err(422, "INVALID_REQUEST")
    try:
        credential = device_revocation_credential() if action != "register" else None
        proof, result = await run_in_threadpool(
            _signed_history, request, bytes(payload), _SESSION_DEVICES_PATH,
            lambda ctx: _session_devices(ctx, action, idp_available=credential is not None, **fields),
        )
        if result.get("idp_unavailable"):
            return _err(503, "IDP_REVOCATION_UNAVAILABLE")
        if result.get("legacy_unbound"):
            logging.getLogger(__name__).info("product_session_revoked_without_idp_binding count=%d",
                                             result["legacy_unbound"])
        # This runs after COMMIT. Never expose the IdP session identifier.
        idp_sessions = result.get("idp_sessions", ())
        if idp_sessions:
            if not await run_in_threadpool(revoke_keycloak_sessions, credential, idp_sessions):
                return _err(503, "IDP_REVOCATION_PENDING")
            def acknowledge_idp():
                with _conn("history") as conn, conn.transaction():
                    conn.execute("""SELECT auth_l1.complete_session_device_revocation(
                       %s,%s,%s,%s,%s::text[])""", (
                        proof.owner_id, session_ref_digest(proof.session_ref), proof.epoch,
                        proof.generation, idp_sessions,
                    ))
            await run_in_threadpool(acknowledge_idp)
        response = JSONResponse({key: result[key] for key in ("revoked", "registered") if key in result})
    except _HISTORY_ERRORS as exc:
        response = _history_error(exc)
    response.headers["Cache-Control"] = "no-store"
    return response
