"""Private assessment routes backed by the signed product transaction."""

import json

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.assessments.service import (
    AssessmentConflict, active_assessment, latest_draft, save_draft, submit_assessment,
)


def build_assessments_router(signed_history, history_errors, history_error):
    router = APIRouter(prefix="/v1/assessments")

    async def execute(request, path, operation, *, write=False):
        raw = bytearray()

        def run(ctx):
            if write:
                return operation(ctx, json.loads(raw.decode("utf-8")))
            return operation(ctx)

        try:
            if request.scope.get("query_string"):
                raise ValueError()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > (4096 if write else 0):
                    raise ValueError()
                raw.extend(chunk)
            _, result = await run_in_threadpool(signed_history, request, bytes(raw), path, run)
        except (ValueError, RecursionError):
            return JSONResponse({"error": "INVALID_REQUEST"}, 422, {"Cache-Control": "no-store"})
        except AssessmentConflict:
            return JSONResponse({"error": "ASSESSMENT_CONFLICT"}, 409, {"Cache-Control": "no-store"})
        except history_errors as exc:
            return history_error(exc)
        return JSONResponse(jsonable_encoder(result), headers={"Cache-Control": "no-store"})

    @router.get("/active")
    async def active(request: Request):
        return await execute(request, b"/v1/assessments/active",
                             lambda ctx: {"assessment": active_assessment(ctx["conn"], ctx["owner"])})

    @router.get("/draft")
    async def get_draft(request: Request):
        return await execute(request, b"/v1/assessments/draft",
                             lambda ctx: {"draft": latest_draft(ctx["conn"], ctx["owner"])})

    @router.put("/draft")
    async def put_draft(request: Request):
        return await execute(request, b"/v1/assessments/draft",
                             lambda ctx, payload: {"draft": save_draft(ctx["conn"], ctx["owner"], payload)},
                             write=True)

    @router.post("/submit")
    async def submit(request: Request):
        return await execute(request, b"/v1/assessments/submit",
                             lambda ctx, payload: {"attempt": submit_assessment(
                                 ctx["conn"], ctx["owner"], payload)}, write=True)

    return router
