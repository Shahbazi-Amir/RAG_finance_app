"""Isolated HTTP demonstration. The production process never imports this module."""

from collections import OrderedDict
import json
import os
from pathlib import Path
import re
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request as HttpRequest, build_opener

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import psycopg
from psycopg.rows import dict_row

from apps.api.routers.documents import build_documents_router
from apps.api.routers.actions import build_actions_router
from apps.api.routers.admin import build_admin_router
from apps.api.routers.assessments import build_assessments_router
from apps.api.routers.profile import build_profile_router
from scripts.phase4.seed_ephemeral_test_data import ORG_HIGH, ORG_LOW, OWNERS
from scripts.phase4.smoke_test import NoRedirect, SmokeError, run_smoke
from src.phase4.assessments.context import load_chat_presentation
from src.phase4.orchestrator.cards import message_finances


if os.getenv("DEPLOY_MODE") != "ip_test" or os.getenv("P4_DB_NAME") != "phase4_ephemeral":
    raise RuntimeError("HTTP preview requires the isolated ip_test deployment.")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
_CLIENT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_KEY = re.compile(r"[A-Za-z0-9_-]{8,128}")
_REPLIES = OrderedDict()
_LOCK = Lock()


class Denied(Exception):
    pass


def private_json(data, code=200):
    return JSONResponse(data, code, {"Cache-Control": "no-store"})


def _error(exc):
    return private_json({"error": "FORBIDDEN" if isinstance(exc, Denied) else "PREVIEW_UNAVAILABLE"},
                        403 if isinstance(exc, Denied) else 503)


def _connect():
    return psycopg.connect(host="postgres", dbname="phase4_ephemeral", user="history_app",
                           password=Path("/run/p4-api/history-password").read_text().strip(),
                           connect_timeout=3, row_factory=dict_row)


def _transaction(request, raw, expected, action):
    if request.scope.get("raw_path") != expected:
        raise Denied()
    origin = request.headers.get("origin")
    if (origin is not None or request.method != "GET") and origin != os.getenv("P4_PUBLIC_ORIGIN"):
        raise Denied()
    actor = request.headers.get("x-p4-preview-actor") or request.cookies.get("p4_actor")
    owner = OWNERS.get(actor)
    if owner is None:
        raise Denied()
    with _connect() as conn, conn.transaction():
        conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        return None, action({"conn": conn, "owner": owner})


_errors = (Denied, psycopg.Error, OSError)
for factory in (build_profile_router, build_assessments_router, build_actions_router, build_admin_router, build_documents_router):
    app.include_router(factory(_transaction, _errors, _error))


@app.get("/healthz")
def readiness():
    try:
        with _connect() as conn:
            row = conn.execute("SELECT current_database() AS database, current_user AS role").fetchone()
            if row != {"database": "phase4_ephemeral", "role": "history_app"}:
                raise Denied()
    except _errors as exc:
        return _error(exc)
    return private_json({"ok": True})


def _correlation(reference, key):
    if (not isinstance(reference, str) or not _CLIENT_ID.fullmatch(reference)
            or not isinstance(key, str) or not _KEY.fullmatch(key)):
        raise ValueError()
    return reference, key


@app.post("/v1/messages")
async def chat(request: Request):
    try:
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > 8192:
                raise ValueError()
            raw.extend(part)
        payload = json.loads(raw)
        question = payload["question"]
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000:
            raise ValueError()
        reference = _correlation(payload["client_message_id"], payload["idempotency_key"])

        def prepare(ctx):
            owner = ctx["owner"]
            result = load_chat_presentation(ctx["conn"], owner, message_finances(question))
            reply = result.local_reply or "برای شروع، شاخص‌های مالی و اقدام پیشنهادی را بررسی کنید."
            with _LOCK:
                _REPLIES[owner, *reference] = {
                    "kind": "arvan_staging_live_result", "contract_version": "staging.arvan_live_result.v1",
                    "state": "READY", "outcome": "CONVERSATIONAL", "claims": [], "reply": reply,
                    **({"ui_cards": result.ui_cards} if result.ui_cards else {}),
                }
                if len(_REPLIES) > 80:
                    _REPLIES.popitem(last=False)
            return {"accepted": True}

        _, response = _transaction(request, raw, b"/v1/messages", prepare)
    except (ValueError, KeyError, TypeError, RecursionError):
        return private_json({"error": "INVALID_REQUEST"}, 422)
    except _errors as exc:
        return _error(exc)
    return private_json(response, 202)


@app.get("/v1/message-requests/live-result")
def live_result(request: Request):
    try:
        reference = _correlation(request.query_params.get("client_message_id"),
                                 request.query_params.get("idempotency_key"))
        _, result = _transaction(request, b"", b"/v1/message-requests/live-result",
                                 lambda ctx: _REPLIES.get((ctx["owner"], *reference)))
    except ValueError:
        return private_json({"error": "INVALID_REQUEST"}, 422)
    except _errors as exc:
        return _error(exc)
    return private_json(result or {"error": "NOT_FOUND"}, 200 if result else 404)


def smoke_preview():
    actors = {"member": "member-2", "admin": "admin", "hr": "hr"}

    class Client:
        def request(self, role, method, path, *, query=(), payload=None, expected=(200,)):
            query_string = urlencode(query)
            data = json.dumps(payload).encode() if payload is not None else None
            request = HttpRequest(
                "http://127.0.0.1:8080" + path + ("?" + query_string if query_string else ""),
                data=data, method=method, headers={"X-P4-Preview-Actor": actors[role],
                                                  "Content-Type": "application/json",
                                                  "Origin": os.environ["P4_PUBLIC_ORIGIN"]},
            )
            try:
                response = build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=10)
            except HTTPError as exc:
                response = exc
            with response:
                if response.status not in expected:
                    raise SmokeError(f"{method} {path}: unexpected HTTP {response.status}")
                return json.load(response)

    return run_smoke(Client(), ORG_LOW, ORG_HIGH)
