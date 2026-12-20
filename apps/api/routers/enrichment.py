"""Signed scientific enrichment and published question bank routes."""

import json
from uuid import uuid4

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.enrichment import service, draft_generator, reindex
from src.phase4.billing.meter import connection_meter, meter_context
from src.phase4.billing.service import PlanQuotaExceeded


def build_enrichment_router(signed, history_errors, history_error):
    router = APIRouter()
    headers = {"Cache-Control": "no-store"}

    def register(method, path, operation):
        async def dispatch(request: Request, item_id=None):
            raw = bytearray()
            try:
                async for part in request.stream():
                    if len(raw) + len(part) > 256000:
                        return JSONResponse({"error": "BODY_TOO_LARGE"}, 413, headers)
                    raw.extend(part)

                def action(ctx):
                    query = request.query_params
                    if len(query.multi_items()) != len(query) or (query and operation not in ("bank", "sync_list")):
                        raise ValueError()
                    if method == "GET" and raw:
                        raise ValueError()
                    if operation == "bank":
                        return service.bank(ctx["conn"], dict(query))
                    if operation == "sync_list":
                        if not query.keys() <= {"offset"}:
                            raise ValueError()
                        return reindex.list_sync(ctx["conn"], offset=int(query.get("offset", 0)))
                    payload = json.loads(raw) if raw else {}
                    if operation == "sync_item":
                        if payload != {}:
                            raise ValueError()
                        return reindex.sync_item(ctx["conn"], item_id)
                    if operation == "generate":
                        if not isinstance(payload, dict) or set(payload) != {"question"}:
                            raise ValueError()
                        service.manage(ctx["conn"], "access")
                        with meter_context(connection_meter(ctx["conn"], ctx.get("request_id") or str(uuid4()))):
                            return draft_generator.generate(payload["question"])
                    return service.manage(ctx["conn"], operation, item_id, payload)

                _, result = await run_in_threadpool(
                    signed, request, bytes(raw), path.format(item_id=item_id).encode(), action,
                )
                return JSONResponse(result, 201 if operation == "create" else 200, headers)
            except PlanQuotaExceeded as exc:
                return JSONResponse({"code": exc.code, "usage": exc.details}, 429,
                                    {**headers, "X-Chat-Error-Code": "QUOTA_OR_SESSION_EXPIRED"})
            except service.EnrichmentError as exc:
                return JSONResponse({"error": exc.code}, exc.status, headers)
            except (ValueError, TypeError, RecursionError):
                return JSONResponse({"error": "INVALID_REQUEST"}, 422, headers)
            except history_errors as exc:
                return history_error(exc)

        if "{item_id}" in path:
            async def item(request: Request, item_id: str):
                return await dispatch(request, item_id)
            endpoint = item
        else:
            async def collection(request: Request):
                return await dispatch(request)
            endpoint = collection
        router.add_api_route(path, endpoint, methods=[method], name="enrichment_" + operation)

    prefix = "/v1/admin/enrichment"
    for method, suffix, operation in (
        ("GET", "/queue", "queue"), ("PATCH", "/queue/{item_id}", "queue_status"),
        ("GET", "/drafts", "list"), ("POST", "/drafts", "create"),
        ("PATCH", "/drafts/{item_id}", "edit"), ("POST", "/generate", "generate"),
        ("POST", "/drafts/{item_id}/review", "review"),
        ("POST", "/drafts/{item_id}/approve", "approve"),
        ("POST", "/drafts/{item_id}/publish", "publish"),
        ("POST", "/drafts/{item_id}/rollback", "rollback"),
        ("POST", "/drafts/{item_id}/unpublish", "rollback"),
        ("GET", "/drafts/{item_id}/export", "export"),
        ("GET", "/index-sync", "sync_list"),
        ("POST", "/drafts/{item_id}/sync", "sync_item"),
    ):
        register(method, prefix + suffix, operation)
    register("GET", "/v1/qa-bank", "bank")
    register("GET", "/v1/specialist/enrichment/drafts", "list")
    return router
