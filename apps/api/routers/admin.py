"""Signed administration and anonymous organizational reporting endpoints."""

import json

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.admin import service


def build_admin_router(signed_history, history_errors, history_error):
    router = APIRouter()
    no_store = {"Cache-Control": "no-store"}

    async def execute(request, path, operation, *, permission=None, query=None):
        raw = bytearray()
        write = request.method != "GET"

        def run(ctx):
            conn = ctx["conn"]
            if permission is not None:
                access = service.read_access(conn)
                if (permission == "admin" and not access["admin"]
                        or permission == "hr" and not access["organizations"]):
                    raise service.AccessDenied()
            value = None
            if request.query_params:
                if query is None or list(request.query_params.keys()) != [query[0]]:
                    raise ValueError()
                values = request.query_params.getlist(query[0])
                if len(values) != 1 or not query[1].fullmatch(values[0]):
                    raise ValueError()
                value = values[0]
            if write:
                value = json.loads(raw.decode("utf-8"))
                if not isinstance(value, dict):
                    raise ValueError()
            return operation(conn, value)

        try:
            async for chunk in request.stream():
                if len(raw) + len(chunk) > (4096 if write else 0):
                    raise ValueError()
                raw.extend(chunk)
            _, result = await run_in_threadpool(signed_history, request, bytes(raw), path, run)
        except service.AccessDenied:
            return JSONResponse({"error": "FORBIDDEN"}, 403, no_store)
        except service.MemberNotFound:
            return JSONResponse({"error": "MEMBERSHIP_NOT_FOUND"}, 404, no_store)
        except (ValueError, RecursionError):
            return JSONResponse({"error": "INVALID_REQUEST"}, 422, no_store)
        except history_errors as exc:
            return history_error(exc)
        return JSONResponse(jsonable_encoder(result), headers=no_store)

    @router.get("/v1/coach-access")
    async def access(request: Request):
        return await execute(request, b"/v1/coach-access", lambda conn, _: service.read_access(conn))

    @router.get("/v1/admin/overview")
    async def overview(request: Request):
        return await execute(request, b"/v1/admin/overview", lambda conn, _: service.overview(conn),
                             permission="admin")

    @router.get("/v1/admin/users")
    async def users(request: Request):
        return await execute(request, b"/v1/admin/users", service.users, permission="admin",
                             query=("cursor", service.USER_ID))

    @router.patch("/v1/admin/users/{user_id}")
    async def update_user(request: Request, user_id: str):
        if not service.USER_ID.fullmatch(user_id):
            return JSONResponse({"error": "INVALID_REQUEST"}, 422, no_store)
        return await execute(request, b"/v1/admin/users/" + user_id.encode("ascii"),
                             lambda conn, data: service.update_user(conn, user_id, data), permission="admin")

    @router.get("/v1/admin/settings")
    @router.put("/v1/admin/settings")
    async def settings(request: Request):
        return await execute(request, b"/v1/admin/settings", service.settings, permission="admin")

    @router.get("/v1/hr/report")
    async def hr_report(request: Request):
        return await execute(request, b"/v1/hr/report", service.hr_report, permission="hr",
                             query=("org", service.ORG_SLUG))

    return router
