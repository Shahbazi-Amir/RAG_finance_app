"""Signed owner-scoped action checklist routes."""

import json
import re

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.actions.service import ActionNotFound, create_actions, list_actions, set_completed


def build_actions_router(signed_history, history_errors, history_error):
    router = APIRouter()
    no_store = {"Cache-Control": "no-store"}

    async def execute(request, path, operation, *, success=200):
        raw = bytearray()
        write = request.method != "GET"

        def run(ctx):
            payload = json.loads(raw.decode("utf-8")) if write else None
            return operation(ctx["conn"], ctx["owner"], payload)

        try:
            if request.scope.get("query_string"):
                raise ValueError()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > (4096 if write else 0):
                    raise ValueError()
                raw.extend(chunk)
            _, result = await run_in_threadpool(signed_history, request, bytes(raw), path, run)
        except (ValueError, RecursionError):
            return JSONResponse({"error": "INVALID_REQUEST"}, 422, no_store)
        except ActionNotFound:
            return JSONResponse({"error": "ACTION_NOT_FOUND"}, 404, no_store)
        except history_errors as exc:
            return history_error(exc)
        return JSONResponse(jsonable_encoder(result), success, no_store)

    @router.get("/v1/actions")
    async def read_actions(request: Request):
        return await execute(request, b"/v1/actions", lambda conn, owner, _: {"items": list_actions(conn, owner)})

    @router.post("/v1/actions")
    async def add_actions(request: Request):
        return await execute(request, b"/v1/actions",
                             lambda conn, owner, payload: {"items": create_actions(conn, owner, payload)},
                             success=201)

    @router.patch("/v1/actions/{action_id}")
    async def update_action(action_id: str, request: Request):
        if not re.fullmatch(r"[a-f0-9]{32}", action_id):
            return JSONResponse({"error": "ACTION_NOT_FOUND"}, 404, no_store)
        return await execute(request, b"/v1/actions/" + action_id.encode("ascii"),
                             lambda conn, owner, payload: {"item": set_completed(conn, owner, action_id, payload)})

    return router
