"""Structured coach responses and ingestion behind the signed owner boundary."""

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.orchestrator.cleo import EventConflict, coach_turn, ingest_event


def build_cleo_router(signed, history_errors, history_error):
    router = APIRouter()
    no_store = {"Cache-Control": "no-store"}

    def add(path, operation):
        async def handler(request: Request):
            raw = bytearray()

            def run(ctx):
                return operation(ctx["conn"], ctx["owner"], json.loads(raw))

            try:
                if request.scope.get("query_string"):
                    raise ValueError()
                async for part in request.stream():
                    if len(raw) + len(part) > 4096:
                        return JSONResponse({"error": "INVALID_COACH_INPUT"}, 413, no_store)
                    raw.extend(part)
                _, result = await run_in_threadpool(signed, request, bytes(raw), path.encode(), run)
            except EventConflict:
                return JSONResponse({"error": "EVENT_IDEMPOTENCY_CONFLICT"}, 409, no_store)
            except (ValueError, RecursionError):
                return JSONResponse({"error": "INVALID_COACH_INPUT"}, 422, no_store)
            except TimeoutError:
                return JSONResponse({"error": "COACH_TIMEOUT"}, 504,
                                    {**no_store, "X-Chat-Error-Code": "TIMEOUT"})
            except history_errors as exc:
                return history_error(exc)
            return JSONResponse(result, headers=no_store)

        router.add_api_route(path, handler, methods=["POST"], name=operation.__name__)

    add("/v1/coach/events/ingest", ingest_event)
    add("/v1/coach/turns", coach_turn)
    return router
