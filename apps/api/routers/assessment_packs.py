"""Signed assessment pack routes, mounted alongside the legacy assessment router."""

import json
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.routing import Match

from src.phase4.assessments.packs import (
    PackConflict, PackForbidden, PackNotFound, manage_pack, pack_detail, published_packs,
)
from src.phase4.assessments.service import (
    AssessmentConflict, active_assessment, latest_draft, save_draft, submit_assessment,
)
from src.phase4.domain.pack_validator import CODE
from src.phase4.assessments.hub import catalog as grouped_catalog, grouping, chat_assessment


class PackQueryRoute(APIRoute):
    """Leave legacy calls on their original handlers when no pack is selected."""

    def matches(self, scope):
        match, child_scope = super().matches(scope)
        if match is not Match.NONE and "pack_code" not in parse_qs(
            scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True
        ):
            return Match.NONE, {}
        return match, child_scope


def build_assessment_packs_router(signed, history_errors, history_error):
    router = APIRouter()
    legacy = APIRouter(route_class=PackQueryRoute)

    async def dispatch(request, path, action):
        def response(status, content):
            return JSONResponse(status_code=status, content=jsonable_encoder(content),
                                headers={"Cache-Control": "no-store"})

        raw = bytearray()
        try:
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 60_000:
                    return response(413, {"error": "ASSESSMENT_BODY_TOO_LARGE"})
                raw.extend(chunk)

            def call(ctx):
                if request.method == "GET" and raw:
                    raise ValueError("درخواست خواندن نباید بدنه داشته باشد.")
                payload = json.loads(raw) if raw else {}
                return action(ctx["conn"], ctx["owner"], payload)

            _, result = signed(request, bytes(raw), path.encode("utf-8"), call)
            return response(200, result)
        except PackForbidden:
            return response(403, {"error": "ADMIN_REQUIRED"})
        except PackNotFound:
            return response(404, {"error": "ASSESSMENT_PACK_NOT_FOUND"})
        except (PackConflict, AssessmentConflict) as exc:
            return response(409, {"error": "ASSESSMENT_CONFLICT", "detail": str(exc)})
        except (ValueError, RecursionError) as exc:
            detail = str(exc) if isinstance(exc, ValueError) and not isinstance(
                exc, (UnicodeError, json.JSONDecodeError)
            ) else "بدنهٔ JSON معتبر نیست."
            return response(422, {"error": "INVALID_ASSESSMENT", "detail": detail})
        except history_errors as exc:
            return history_error(exc)

    @router.get("/v1/assessments/packs")
    async def catalog(request: Request):
        return await dispatch(request, "/v1/assessments/packs",
                              lambda conn, owner, _: {"items": published_packs(conn, owner)})

    @router.get("/v1/assessments/hub")
    async def hub(request: Request):
        def action(conn, owner, _):
            if len(request.query_params.multi_items()) != len(request.query_params):
                raise ValueError("فیلتر تکراری معتبر نیست.")
            return grouped_catalog(conn, owner, dict(request.query_params))
        return await dispatch(request, "/v1/assessments/hub", action)

    @router.put("/v1/admin/assessment-categories")
    async def categories(request: Request):
        return await dispatch(request, "/v1/admin/assessment-categories",
                              lambda conn, owner, payload: grouping(conn, payload))

    @router.post("/v1/assessments/chat")
    @router.post("/v1/coach/assessments")
    async def chat(request: Request):
        path = "/v1/coach/assessments" if request.url.path == "/v1/coach/assessments" else "/v1/assessments/chat"
        def action(conn, owner, payload):
            if request.query_params:
                raise ValueError("پارامترهای درخواست معتبر نیستند.")
            return chat_assessment(conn, owner, payload)
        return await dispatch(request, path, action)

    @router.get("/v1/assessments/packs/{pack_code}")
    async def detail(request: Request, pack_code: str):
        def action(conn, owner, _):
            result = pack_detail(conn, owner, pack_code) if CODE.fullmatch(pack_code) else None
            if result is None:
                raise PackNotFound()
            return result

        return await dispatch(request, "/v1/assessments/packs/" + pack_code, action)

    def register_legacy(method, endpoint, operation, field):
        path = "/v1/assessments/" + endpoint

        async def route(request: Request):
            def action(conn, owner, payload):
                values = request.query_params.getlist("pack_code")
                if len(values) != 1 or len(request.query_params) != 1 or not CODE.fullmatch(values[0]):
                    raise ValueError("شناسهٔ بسته معتبر نیست.")
                code = values[0]
                if method == "GET":
                    return {field: operation(conn, owner, code)}
                if not isinstance(payload, dict) or payload.get("pack_code", code) != code:
                    raise ValueError("شناسهٔ بستهٔ درخواست یکسان نیست.")
                return {field: operation(conn, owner, {**payload, "pack_code": code})}

            return await dispatch(request, path, action)

        legacy.add_api_route(path, route, methods=[method], include_in_schema=False)

    register_legacy("GET", "active", active_assessment, "assessment")
    register_legacy("GET", "draft", latest_draft, "draft")
    register_legacy("PUT", "draft", save_draft, "draft")
    register_legacy("POST", "submit", submit_assessment, "attempt")
    router.include_router(legacy)

    base = "/v1/admin/assessment-packs"

    def register_admin(method, suffix, action):
        path = base + suffix

        async def collection(request: Request):
            return await dispatch(request, path,
                                  lambda conn, owner, payload: manage_pack(conn, owner, action, payload=payload))

        async def version(request: Request, version_id: int):
            def run(conn, owner, payload):
                if not 1 <= version_id < 2**63:
                    raise PackNotFound()
                return manage_pack(conn, owner, action, version_id, payload)

            return await dispatch(request, path.format(version_id=version_id), run)

        router.add_api_route(path, version if "{version_id}" in suffix else collection,
                             methods=[method], name=f"assessment_pack_{action}")

    for method, suffix, action in (
        ("GET", "", "list"), ("POST", "", "create"), ("POST", "/import", "import"),
        ("PUT", "/{version_id}", "update"), ("POST", "/{version_id}/validate", "validate"),
        ("POST", "/{version_id}/publish", "publish"), ("POST", "/{version_id}/archive", "archive"),
        ("GET", "/{version_id}/export", "export"),
    ):
        register_admin(method, suffix, action)
    return router
