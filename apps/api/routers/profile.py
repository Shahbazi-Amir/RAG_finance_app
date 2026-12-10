"""Signed routes for owner-scoped financial profiles."""

import json

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.profile.service import latest_snapshot, save_snapshot


_PATH = b"/v1/profile"
_MAX_BODY_BYTES = 4096


def build_profile_router(signed_history, history_errors, history_error):
    router = APIRouter()

    @router.api_route("/v1/profile", methods=["GET", "POST"])
    async def profile(request: Request):
        raw = bytearray()
        try:
            if request.scope.get("query_string"):
                raise ValueError()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > _MAX_BODY_BYTES:
                    raise ValueError()
                raw.extend(chunk)
            if request.method == "GET":
                if raw:
                    raise ValueError()

                def operation(ctx):
                    return latest_snapshot(ctx["conn"], ctx["owner"])
            else:
                def operation(ctx):
                    payload = json.loads(raw.decode("utf-8"))
                    return save_snapshot(ctx["conn"], ctx["owner"], payload)

            _, snapshot = await run_in_threadpool(
                signed_history, request, bytes(raw), _PATH, operation,
            )
        except (ValueError, RecursionError):
            return JSONResponse({"error": "INVALID_REQUEST"}, status_code=422,
                                headers={"Cache-Control": "no-store"})
        except history_errors as exc:
            return history_error(exc)
        amounts = ({
            field: str(amount) for field, amount in snapshot.items() if field.endswith("_toman")
        } if snapshot else None)
        return JSONResponse({"snapshot": jsonable_encoder(snapshot), **({"amounts": amounts} if amounts else {})},
                            status_code=201 if request.method == "POST" else 200,
                            headers={"Cache-Control": "no-store"})

    return router
