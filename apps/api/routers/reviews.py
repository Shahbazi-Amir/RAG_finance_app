"""Signed owner and specialist routes for the review queue."""

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.phase4.reviews.service import ReviewError, specialist_review, user_review


def build_reviews_router(signed, history_errors, history_error):
    router = APIRouter()

    def register(method, path, operation, handler):
        async def dispatch(request: Request, review_id: str | None = None):
            def response(status, data):
                return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})

            raw = bytearray()
            try:
                async for chunk in request.stream():
                    if len(raw) + len(chunk) > 20_000:
                        return response(413, {"error": "REVIEW_BODY_TOO_LARGE"})
                    raw.extend(chunk)

                def action(ctx):
                    query = request.query_params
                    if query and (handler is not specialist_review or operation != "list"
                                  or len(query.multi_items()) != len(query)):
                        raise ValueError("پارامترهای درخواست معتبر نیستند.")
                    if request.method == "GET" and raw:
                        raise ValueError("درخواست خواندن نباید بدنه داشته باشد.")
                    payload = dict(query) if request.method == "GET" else json.loads(raw) if raw else {}
                    return handler(ctx["conn"], operation, review_id, payload)

                expected = path.format(review_id=review_id)
                _, result = signed(request, bytes(raw), expected.encode("utf-8"), action)
                return response(201 if operation == "request" else 200, result)
            except ReviewError as exc:
                return response(exc.status, {"error": exc.code})
            except (UnicodeError, RecursionError, json.JSONDecodeError):
                return response(422, {"error": "INVALID_REVIEW"})
            except ValueError as exc:
                return response(422, {"error": "INVALID_REVIEW", "detail": str(exc)})
            except history_errors as exc:
                return history_error(exc)

        # A collection route must not accept an unbound review ID as a query parameter.
        if "{review_id}" in path:
            async def item(request: Request, review_id: str):
                return await dispatch(request, review_id)
            endpoint = item
        else:
            async def collection(request: Request):
                return await dispatch(request)
            endpoint = collection
        router.add_api_route(path, endpoint, methods=[method], name=f"{handler.__name__}_{operation}")

    for method, suffix, operation in (
        ("POST", "/request", "request"), ("GET", "/my", "list"),
        ("POST", "/{review_id}/consent", "consent"),
    ):
        register(method, "/v1/reviews" + suffix, operation, user_review)
    for method, suffix, operation in (
        ("GET", "", "list"), ("GET", "/{review_id}", "detail"),
        ("POST", "/{review_id}/claim", "claim"), ("POST", "/{review_id}/decision", "decision"),
    ):
        register(method, "/v1/specialist/reviews" + suffix, operation, specialist_review)
    return router
