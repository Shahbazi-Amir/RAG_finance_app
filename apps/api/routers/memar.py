"""Signed routes for financial summaries and owner-private worksheets."""

import json
import re

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from src.phase4.assessments.worksheets import WorksheetNotFound, list_worksheets, save_worksheet, to_actions
from src.phase4.profile.service import memar_summary, save_snapshot


_ID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")


def build_memar_router(signed, history_errors, history_error):
    router = APIRouter()

    def register(method, path, operation):
        async def dispatch(request: Request, worksheet_id=None):
            def response(status, data):
                return JSONResponse(jsonable_encoder(data), status_code=status, headers={"Cache-Control": "no-store"})

            raw = bytearray()
            try:
                async for chunk in request.stream():
                    if len(raw) + len(chunk) > 60_000:
                        return response(413, {"error": "MEMAR_BODY_TOO_LARGE"})
                    raw.extend(chunk)

                def run(ctx):
                    conn, owner = ctx["conn"], ctx["owner"]
                    query = request.query_params
                    if query and (operation != "list" or len(query.multi_items()) != 1 or "worksheet_type" not in query):
                        raise ValueError("پارامتر درخواست معتبر نیست.")
                    if method == "GET" and raw:
                        raise ValueError("درخواست خواندن نباید بدنه داشته باشد.")
                    if worksheet_id and not _ID.fullmatch(worksheet_id):
                        raise WorksheetNotFound()
                    if operation == "summary":
                        return memar_summary(conn, owner)
                    if operation == "list":
                        return {"items": list_worksheets(conn, owner, query.get("worksheet_type"))}
                    payload = json.loads(raw) if raw else {}
                    if operation == "profile_save":
                        save_snapshot(conn, owner, payload)
                        return memar_summary(conn, owner)
                    if operation == "actions":
                        if payload != {}:
                            raise ValueError("فیلدهای درخواست معتبر نیستند.")
                        return {"items": to_actions(conn, owner, worksheet_id)}
                    return {"item": save_worksheet(conn, owner, payload, worksheet_id)}

                expected = path.format(worksheet_id=worksheet_id)
                _, result = signed(request, bytes(raw), expected.encode("utf-8"), run)
                return response(201 if operation == "create" else 200, result)
            except WorksheetNotFound:
                return response(404, {"error": "WORKSHEET_NOT_FOUND"})
            except (UnicodeError, RecursionError, json.JSONDecodeError):
                return response(422, {"error": "INVALID_MEMAR_INPUT"})
            except ValueError as exc:
                return response(422, {"error": "INVALID_MEMAR_INPUT", "detail": str(exc)})
            except history_errors as exc:
                return history_error(exc)

        if "{worksheet_id}" in path:
            async def item(request: Request, worksheet_id: str):
                return await dispatch(request, worksheet_id)
            endpoint = item
        else:
            async def collection(request: Request):
                return await dispatch(request)
            endpoint = collection
        router.add_api_route(path, endpoint, methods=[method], name="memar_" + operation)

    for method, path, operation in (
        ("GET", "/v1/profile/memar-summary", "summary"), ("PUT", "/v1/profile/memar-summary", "profile_save"),
        ("GET", "/v1/worksheets", "list"), ("POST", "/v1/worksheets", "create"),
        ("PUT", "/v1/worksheets/{worksheet_id}", "update"),
        ("POST", "/v1/worksheets/{worksheet_id}/to-actions", "actions"),
    ):
        register(method, path, operation)
    return router
