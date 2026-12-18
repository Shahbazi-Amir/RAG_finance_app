"""Signed owner and specialist routes for the review queue."""

import json
from hashlib import sha256

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from src.phase4.reviews.service import ReviewError, specialist_review, user_review, consultation_request, consultation_case
from src.phase4.reviews import audio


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
    async def consultation_dispatch(request, path, operation, review_id=None, kind=None):
        raw = bytearray()
        created = []
        headers = {"Cache-Control": "no-store"}
        try:
            async for chunk in request.stream():
                if len(raw) + len(chunk) > (audio.MAX_AUDIO_BYTES if operation == "upload" else 20_000):
                    return JSONResponse({"error": "REVIEW_BODY_TOO_LARGE"}, 413, headers)
                raw.extend(chunk)

            def action(ctx):
                if request.query_params or (request.method == "GET" and raw):
                    raise ValueError()
                conn = ctx["conn"]
                if operation == "request":
                    return consultation_request(conn, json.loads(raw))
                if operation == "upload":
                    return audio.upload(conn, review_id, kind, bytes(raw), created)
                if operation == "download":
                    return audio.download(conn, review_id)
                if raw and json.loads(raw) != {}:
                    raise ValueError()
                result = consultation_case(conn, operation, review_id)
                if operation == "package":
                    try:
                        consultation_case(conn, "download", review_id)
                        result["audio_uploaded"] = True
                    except ReviewError as exc:
                        if exc.status != 404:
                            raise
                        result["audio_uploaded"] = False
                return {key: value for key, value in result.items() if key != "storage_key"}

            signed_body = bytes(raw)
            marker = request.headers.get("x-document-body")
            if marker is not None:
                media = request.headers.get("content-type", "")
                expected_media = audio.AUDIO_TYPES.get(kind) if operation == "upload" else "application/json" if operation == "request" else None
                if marker != "sha256-v1" or not expected_media or media != expected_media:
                    raise ValueError()
                signed_body = f"phase4-document-body-v1\n{len(raw)}\n{sha256(raw).hexdigest()}\n{media}".encode("ascii")
            _, result = await run_in_threadpool(signed, request, signed_body, path.encode(), action)
            if operation == "download":
                data, media_type = result
                return Response(data, media_type=media_type, headers={**headers, "X-Content-Type-Options": "nosniff"})
            status = 409 if result.get("error") == "profile_incomplete" else 201 if operation in ("request", "upload") else 200
            return JSONResponse(result, status, headers)
        except ReviewError as exc:
            audio.discard(created)
            return JSONResponse({"error": exc.code}, exc.status, headers)
        except (ValueError, RecursionError, UnicodeError):
            audio.discard(created)
            return JSONResponse({"error": "INVALID_REVIEW"}, 422, headers)
        except history_errors as exc:
            # Commit status can be ambiguous after a connection failure. Keep the
            # private file so a committed metadata row remains downloadable.
            return history_error(exc)

    @router.post("/v1/reviews/consultation")
    async def request_consultation(request: Request):
        return await consultation_dispatch(request, "/v1/reviews/consultation", "request")

    @router.get("/v1/reviews/{review_id}/package")
    async def package(request: Request, review_id: str):
        return await consultation_dispatch(request, f"/v1/reviews/{review_id}/package", "package", review_id)

    @router.get("/v1/reviews/{review_id}/audio")
    async def download_audio(request: Request, review_id: str):
        return await consultation_dispatch(request, f"/v1/reviews/{review_id}/audio", "download", review_id)

    @router.post("/v1/specialist/reviews/{review_id}/audio/{kind}")
    async def upload_audio(request: Request, review_id: str, kind: str):
        return await consultation_dispatch(request, f"/v1/specialist/reviews/{review_id}/audio/{kind}", "upload", review_id, kind)

    @router.post("/v1/specialist/reviews/{review_id}/audio-publish")
    async def publish_audio(request: Request, review_id: str):
        return await consultation_dispatch(request, f"/v1/specialist/reviews/{review_id}/audio-publish", "publish", review_id)

    return router
