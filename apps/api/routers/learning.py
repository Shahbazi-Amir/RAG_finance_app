"""Learning routes under the existing signed coach service boundary."""

import json

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.assessments.courses import academy_reply, course_catalog, issue_course, record_course
from src.phase4.assessments.context import learning_preferences
from src.phase4.assessments.personalization import save_preferences
from src.phase4.assessments.learning import (
    NotEligible, issue_certificate, learning_dashboard, submit_quiz, verify_certificate,
)


def build_learning_router(signed, history_errors, history_error):
    router = APIRouter(prefix="/v1/learning")

    def reply(content, status=200):
        return JSONResponse(jsonable_encoder(content), status, headers={"Cache-Control": "no-store"})

    def add(suffix, method, operation):
        path = ("/v1/learning" + suffix).encode()

        async def handler(request: Request):
            raw = bytearray()
            try:
                if request.scope.get("query_string"):
                    raise ValueError()
                async for chunk in request.stream():
                    if len(raw) + len(chunk) > 4096:
                        return reply({"error": "INVALID_LEARNING_INPUT"}, 413)
                    raw.extend(chunk)
                if method == "GET" and raw:
                    raise ValueError()

                def execute(ctx):
                    return operation(ctx["conn"], ctx["owner"], json.loads(raw) if raw else None)

                _, result = await run_in_threadpool(signed, request, bytes(raw), path, execute)
                if result is None:
                    return reply({"error": "CERTIFICATE_NOT_FOUND"}, 404)
                return reply(result)
            except NotEligible:
                return reply({"error": "CERTIFICATE_NOT_ELIGIBLE"}, 409)
            except (ValueError, RecursionError):
                return reply({"error": "INVALID_LEARNING_INPUT"}, 422)
            except history_errors as exc:
                return history_error(exc)

        router.add_api_route(suffix, handler, methods=[method], name="learning" + suffix.replace("/", "_"))

    add("", "GET", lambda conn, owner, _: learning_dashboard(conn, owner))
    add("/courses", "GET", lambda conn, owner, _: {"courses": course_catalog(conn, owner)})
    add("/activity", "POST", record_course)
    add("/preferences", "GET", lambda conn, owner, _: learning_preferences(conn, owner))
    add("/preferences", "POST", lambda conn, owner, body: {
        "preferences": save_preferences(conn, owner, body), "path": learning_preferences(conn, owner)["path"],
    })
    add("/coach", "POST", academy_reply)
    add("/quiz", "POST", submit_quiz)
    add("/certificate", "POST", lambda conn, owner, body:
        issue_course(conn, owner, body) if isinstance(body, dict) and "course" in body else issue_certificate(conn, owner, body))
    add("/verify", "POST", lambda conn, _, payload: verify_certificate(conn, payload))
    return router
