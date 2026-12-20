"""Signed and Bearer admission for a single typed chat command."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from apps.api.schemas import ChatActionResult
from src.phase4.actions.service import ActionNotFound
from src.phase4.assessments.service import AssessmentConflict
from src.phase4.coaching.roadmap import RoadmapItemNotFound
from src.phase4.ingestion.ledger import LedgerConflict
from src.phase4.orchestrator.chat_actions import ACTION_ADAPTER, ChatCommandError, execute_chat_action
from src.phase4.reviews.service import ReviewError


PATH = "/v1/coach/chat-actions/execute"


def build_chat_actions_router(signed, history_errors, history_error):
    router = APIRouter()

    def response(data, status=200):
        return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})

    @router.post(PATH, response_model=ChatActionResult)
    async def execute(request: Request):
        raw = bytearray()

        def run(ctx):
            conn, owner = ctx["conn"], ctx["owner"]
            conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
            command = ACTION_ADAPTER.validate_json(bytes(raw)).model_dump(mode="json")
            result = execute_chat_action(conn, owner, command)
            # Validate before commit so a malformed domain response cannot leave an ambiguous receipt.
            ChatActionResult.model_validate(result)
            return result

        try:
            if request.query_params:
                raise ValueError()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 16000:
                    return response({"error": "CHAT_ACTION_BODY_TOO_LARGE"}, 413)
                raw.extend(chunk)
            _, result = await run_in_threadpool(signed, request, bytes(raw), PATH.encode(), run)
        except (ChatCommandError, ReviewError) as exc:
            return response({"error": exc.code}, exc.status)
        except (RoadmapItemNotFound, ActionNotFound):
            return response({"error": "CHAT_ACTION_TARGET_NOT_FOUND"}, 404)
        except AssessmentConflict:
            return response({"error": "CHAT_ASSESSMENT_REVISION_CONFLICT"}, 409)
        except LedgerConflict:
            return response({"error": "CHAT_LEDGER_CONFLICT"}, 409)
        except (ValueError, RecursionError):
            return response({"error": "INVALID_CHAT_ACTION"}, 422)
        except history_errors as exc:
            return history_error(exc)
        return response(result)

    return router
