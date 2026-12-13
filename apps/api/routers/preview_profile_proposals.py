"""Owner-scoped confirmation endpoint registered only by the local preview app."""

import json
import re

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool


CONFIRM_PROFILE_PROPOSAL_PATH = b"/v1/profile/chat-proposals/confirm"


class ProposalConflict(Exception):
    """The snapshot shown in the proposal is no longer current."""


def build_preview_profile_proposals_router(confirm, history_errors, history_error):
    router = APIRouter()

    @router.post(CONFIRM_PROFILE_PROPOSAL_PATH.decode())
    async def confirm_chat_proposal(request: Request):
        def response(payload, status=200):
            return JSONResponse(payload, status, {"Cache-Control": "no-store"})

        try:
            body = bytearray()
            async for part in request.stream():
                if len(body) + len(part) > 256:
                    raise ValueError()
                body.extend(part)
            payload = json.loads(body)
            if not isinstance(payload, dict) or set(payload) != {"proposal_id"}:
                raise ValueError()
            ident = payload["proposal_id"]
            if not isinstance(ident, str) or not re.fullmatch(r"[a-f0-9]{32}", ident) or request.query_params:
                raise ValueError()
            saved = await run_in_threadpool(confirm, request, ident)
        except ProposalConflict:
            return response({"error": "PROFILE_CHANGED"}, 409)
        except (ValueError, RecursionError):
            return response({"error": "INVALID_REQUEST"}, 422)
        except history_errors as exc:
            return history_error(exc)
        return response({"saved": True}) if saved else response({"error": "PROPOSAL_NOT_FOUND"}, 404)

    return router
