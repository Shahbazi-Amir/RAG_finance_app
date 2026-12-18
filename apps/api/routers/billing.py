"""Signed owner billing and admin plan configuration endpoints."""

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.billing import service
from src.phase4.billing.gateway import GatewayUnavailable


async def signed_json(request, path, signed, history_errors, history_error, action, *, status=200, query=False):
    headers = {"Cache-Control": "no-store"}
    raw = bytearray()
    try:
        async for part in request.stream():
            if len(raw) + len(part) > 8192:
                return JSONResponse({"error": "BODY_TOO_LARGE"}, 413, headers)
            raw.extend(part)

        def run(ctx):
            params = request.query_params
            if (params and not query or len(params.multi_items()) != len(params)
                    or request.method == "GET" and raw):
                raise ValueError()
            payload = dict(params) if request.method == "GET" else json.loads(raw) if raw else {}
            return action(ctx, payload)

        _, data = await run_in_threadpool(signed, request, bytes(raw), path.encode(), run)
        return JSONResponse(data, status, headers)
    except service.PlanQuotaExceeded as exc:
        return JSONResponse({"code": exc.code, "usage": exc.details}, 429,
                            {**headers, "X-Chat-Error-Code": "QUOTA_OR_SESSION_EXPIRED"})
    except service.BillingError as exc:
        return JSONResponse({"error": exc.code}, exc.status, headers)
    except GatewayUnavailable:
        return JSONResponse({"error": "PAYMENT_GATEWAY_UNAVAILABLE"}, 503, headers)
    except (ValueError, RecursionError, UnicodeError, TypeError):
        return JSONResponse({"error": "INVALID_REQUEST"}, 422, headers)
    except history_errors as exc:
        return history_error(exc)


def build_billing_router(signed, history_errors, history_error):
    router = APIRouter()

    async def dispatch(request, path, action, status=200):
        return await signed_json(request, path, signed, history_errors, history_error, action, status=status)

    @router.get("/v1/billing/plans")
    async def plans(request: Request):
        return await dispatch(request, "/v1/billing/plans", lambda ctx, _: service.state(ctx["conn"], "plans"))

    @router.get("/v1/billing/usage")
    async def usage(request: Request):
        return await dispatch(request, "/v1/billing/usage", lambda ctx, _: service.state(ctx["conn"]))

    @router.get("/v1/billing/payments")
    async def orders(request: Request):
        return await dispatch(request, "/v1/billing/payments", lambda ctx, _: service.list_orders(ctx["conn"]))

    @router.post("/v1/billing/payments")
    async def start(request: Request):
        return await dispatch(request, "/v1/billing/payments",
                              lambda ctx, payload: service.start_payment(ctx["conn"], ctx["owner"], payload), 201)

    @router.post("/v1/billing/payments/{order_id}/callback")
    async def callback(request: Request, order_id: str):
        return await dispatch(request, f"/v1/billing/payments/{order_id}/callback",
                              lambda ctx, payload: service.verify_payment(ctx["conn"], order_id, payload))

    @router.patch("/v1/admin/billing/plans/{code}")
    async def update(request: Request, code: str):
        return await dispatch(request, f"/v1/admin/billing/plans/{code}",
                              lambda ctx, payload: service.update_plan(ctx["conn"], code, payload))

    return router
