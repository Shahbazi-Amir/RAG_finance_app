"""Structured coach responses and ingestion behind the signed owner boundary."""

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.orchestrator.cleo import EventConflict, coach_turn_with_receipt, coach_turn_receipt, coach_history, cancel_coach_turn, ingest_event


def build_cleo_router(signed, history_errors, history_error):
    router = APIRouter()
    no_store = {"Cache-Control": "no-store"}

    def add(path, operation):
        async def handler(request: Request):
            raw = bytearray()

            def run(ctx):
                if ctx.get("session_transaction"):
                    ctx["conn"].execute("SELECT set_config('app.owner_id', %s, true)", (ctx["owner"],))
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
    add("/v1/coach/turns", coach_turn_with_receipt)
    add("/v1/coach/turns/cancel", cancel_coach_turn)

    @router.get("/v1/coach/turns/status")
    async def status(request: Request):
        try:
            values = request.query_params.getlist("idempotency_key")
            if len(values) != 1 or len(request.query_params) != 1:
                raise ValueError()
            async for part in request.stream():
                if part:
                    raise ValueError()
            _, result = await run_in_threadpool(
                signed, request, b"", b"/v1/coach/turns/status",
                lambda ctx: coach_turn_receipt(ctx["conn"], ctx["owner"], values[0]),
            )
        except ValueError:
            return JSONResponse({"error": "INVALID_COACH_INPUT"}, 422, no_store)
        except TimeoutError:
            return JSONResponse({"error": "COACH_TIMEOUT"}, 504,
                                {**no_store, "X-Chat-Error-Code": "TIMEOUT"})
        except history_errors as exc:
            return history_error(exc)
        return JSONResponse(result, headers=no_store)
    @router.get("/v1/coach/turns/history")
    async def history(request: Request):
        try:
            conversation = request.query_params.getlist("conversation_id")
            messages = request.query_params.getlist("message_ids")
            if len(conversation) != 1 or len(messages) != 1 or len(request.query_params) != 2:
                raise ValueError()
            async for part in request.stream():
                if part:
                    raise ValueError()
            _, result = await run_in_threadpool(
                signed, request, b"", b"/v1/coach/turns/history",
                lambda ctx: coach_history(ctx["conn"], ctx["owner"], conversation[0], messages[0].split(",")),
            )
        except ValueError:
            return JSONResponse({"error": "INVALID_COACH_INPUT"}, 422, no_store)
        except TimeoutError:
            return JSONResponse({"error": "COACH_TIMEOUT"}, 504,
                                {**no_store, "X-Chat-Error-Code": "TIMEOUT"})
        except history_errors as exc:
            return history_error(exc)
        return JSONResponse(result, headers=no_store)

    return router
