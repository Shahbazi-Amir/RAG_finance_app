"""Standalone phase 4 REST interface."""
import os
import json
import re
from http import HTTPStatus
from typing import Protocol, Literal
from uuid import uuid4

import jwt
import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, TypeAdapter
from apps.api.schemas import (
    CONTRACTS, QUERY_PARAMETERS, REQUIRED_QUERY_PARAMETERS,
    ActionInput, GenerateActions, CompleteAction, ProfileInput,
)

from apps.api import product_session_api as legacy
from src.phase3.storage.postgres.auth_session import map_identity


class ProblemField(BaseModel):
    location: list[str | int] | None
    message: str | None


class ProblemDetails(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    detail: str
    code: str
    trace_id: str
    retry_after: int | None = None
    fields: list[dict] | None = None


class ProblemDetailsContract(ProblemDetails):
    fields: list[ProblemField] | None = None


class FinancialGaps(BaseModel):
    installment_reduction_toman: int
    monthly_savings_shortfall_toman: int
    emergency_fund_shortfall_toman: int


class FinancialMetrics(BaseModel):
    formula_version: str
    dti: float | None
    savings_rate: float | None
    emergency_coverage_months: float | None
    score: int
    status: str
    gaps: FinancialGaps


class FinancialSnapshot(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int
    monthly_income_toman: int
    monthly_expenses_toman: int
    monthly_installments_toman: int
    emergency_fund_toman: int
    currency_input_unit: str
    formula_version: str
    computed_metrics: FinancialMetrics
    created_at: str
    updated_at: str


class ProfileStage(BaseModel):
    id: str
    title: str


class ProfileAnalytics(BaseModel):
    stages: list[ProfileStage]
    current_stage: str | None
    monthly_surplus_toman: str


class ProfileResponse(BaseModel):
    snapshot: FinancialSnapshot | None
    analytics: ProfileAnalytics | None = None
    amounts: dict[str, str] | None = None


class ActionTask(BaseModel):
    id: str
    title: str
    category: Literal["budget", "debt", "savings", "emergency", "planning"]
    priority: Literal["high", "medium", "low"]
    source: str
    is_completed: bool
    created_at: str
    updated_at: str
    completed_at: str | None


class ActionList(BaseModel):
    items: list[ActionTask]


class ActionResponse(BaseModel):
    item: ActionTask


class Verifier(Protocol):
    def __call__(self, token: str) -> dict: ...


ROUTE_ROLES = (
    (b"/v1/admin/", frozenset({"admin"})),
    (b"/v1/specialist/", frozenset({"advisor", "specialist"})),
    (b"/v1/hr/", frozenset({"hr_viewer"})),
    # Published question bank: readable by every authenticated owner. Migration 035's
    # enrichment_bank() only requires app.owner_id, so the admin gate of /v1/admin/*
    # must not extend to /v1/qa-bank.
    (b"/v1/qa-bank", frozenset({"user", "member", "advisor", "specialist", "admin", "hr_viewer"})),
)
AUTHENTICATED_ROLES = ROUTE_ROLES[-1][1]


def required_roles(path):
    for prefix, roles in ROUTE_ROLES:
        if path.startswith(prefix):
            return roles
    return AUTHENTICATED_ROLES


def token_roles(claims):
    """Realm and direct roles; every malformed claim shape fails closed to an empty set."""
    roles = set()
    realm = claims.get("realm_access")
    candidates = realm.get("roles") if isinstance(realm, dict) else None
    for collection in (candidates, claims.get("roles")):
        if isinstance(collection, (list, tuple)):
            roles.update(role for role in collection if isinstance(role, str) and role)
    return roles


def configured_verifier():
    issuer = os.getenv("PHASE4_OIDC_ISSUER")
    audience = os.getenv("PHASE4_OIDC_AUDIENCE")
    url = os.getenv("PHASE4_OIDC_JWKS_URL")
    if not all((issuer, audience, url)):
        return None
    keys = jwt.PyJWKClient(url)

    def verify(token):
        return jwt.decode(token, keys.get_signing_key_from_jwt(token).key,
                          algorithms=["RS256"], issuer=issuer, audience=audience,
                          options={"require": ["iss", "sub", "aud", "exp"]})
    return verify


def connection(env, role):
    conn = psycopg.connect(os.environ[env], row_factory=dict_row, autocommit=True)
    try:
        actual = conn.execute("SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user").fetchone()
        if actual["rolname"] != role or actual["rolsuper"] or actual["rolbypassrls"]:
            raise RuntimeError("Database role rejected")
        return conn
    except BaseException:
        conn.close()
        raise


def resolve_owner(claims):
    with connection("AUTH_MAPPER_DSN", "auth_mapper") as conn:
        return map_identity(conn, claims["iss"], claims["sub"])


def create_app(*, verifier=None, owner_resolver=resolve_owner,
               history_connection=None, signed=legacy._signed_history):
    verifier = verifier or configured_verifier()
    history_connection = history_connection or (lambda: connection("DB_APP_DSN", "history_app"))
    app = FastAPI(title="Financial Coach REST API", version="4.0")
    origins = [origin.strip() for origin in os.getenv("PHASE4_CORS_ALLOWED_ORIGINS", "").split(",")
               if origin.strip() and origin.strip() != "*"]

    def resolve_authenticated_principal(request, raw, path, action):
        headers = request.headers.getlist("authorization")
        if len(headers) != 1 or not headers[0].lower().startswith("bearer "):
            def signed_action(ctx):
                # Legacy admission verifies the session and opens the transaction.
                # Phase 4 services query owner-scoped tables directly in that transaction.
                if ctx.get("session_transaction"):
                    ctx["conn"].execute("SELECT set_config('app.owner_id', %s, true)", (ctx["owner"],))
                return action(ctx)

            return signed(request, raw, path, signed_action)
        try:
            if verifier is None:
                raise jwt.InvalidTokenError()
            claims = verifier(headers[0][7:])
            if not isinstance(claims, dict) or not isinstance(claims.get("sub"), str) or not claims["sub"]:
                raise jwt.InvalidTokenError()
            roles = token_roles(claims)
        except (jwt.PyJWKClientConnectionError, jwt.PyJWKSetError):
            # An unreachable or unusable IdP/JWKS key set is an outage, not a bad credential.
            raise HTTPException(503, "Identity provider temporarily unavailable") from None
        except (jwt.PyJWTError, KeyError, TypeError, ValueError):
            raise legacy.TrustRejected() from None
        if not roles.intersection(required_roles(path)):
            raise HTTPException(403, "Role required")
        mapped = owner_resolver(claims)
        if mapped.get("gate") != "open" or not mapped.get("owner_id"):
            raise legacy.TrustRejected()
        owner = mapped["owner_id"]
        with history_connection() as conn, conn.transaction():
            conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
            return claims, action({"conn": conn, "owner": owner, "request_id": str(uuid4()),
                                   "trace_id": request.state.trace_id, "session_transaction": True})

    codes = {401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT",
             422: "VALIDATION_ERROR", 429: "QUOTA_EXCEEDED", 502: "UNUSABLE_RESPONSE",
             503: "TEMPORARY_UNAVAILABLE", 504: "TIMEOUT"}

    @app.middleware("http")
    async def problems(request: Request, call_next):
        request.state.trace_id = str(uuid4())
        response = await call_next(request)
        if response.status_code < 400:
            return response
        raw = b"".join([part async for part in response.body_iterator])
        try:
            previous = json.loads(raw)
        except ValueError:
            previous = {}
        if not isinstance(previous, dict):
            previous = {}
        status = response.status_code
        title = HTTPStatus(status).phrase
        # Keep the contract's meaningful detail instead of flattening every failure to the
        # generic HTTP phrase: HTTPException strings, legacy error messages and the
        # validation field list all survive the problem+json wrapper.
        detail, fields = title, None
        previous_detail = previous.get("detail")
        if isinstance(previous_detail, list):
            fields = [{"location": item.get("loc"), "message": item.get("msg")}
                      for item in previous_detail if isinstance(item, dict)]
        elif isinstance(previous_detail, str) and previous_detail.strip():
            detail = previous_detail
        else:
            error = previous.get("error")
            message = error.get("message") if isinstance(error, dict) else None
            if isinstance(message, str) and message.strip():
                detail = message
        problem = ProblemDetails(title=title, status=status, detail=detail, fields=fields,
                                 code=codes.get(status, "HTTP_ERROR"), trace_id=request.state.trace_id)
        headers = dict(response.headers)
        headers.pop("content-length", None)
        headers.pop("content-type", None)
        headers["cache-control"] = "no-store"
        if status == 401 and request.headers.get("authorization", "").lower().startswith("bearer "):
            headers["www-authenticate"] = "Bearer"
        if status == 401 and headers.get("x-product-session-invalid") == "1":
            problem.code = "SESSION_EXPIRED"
        if headers.get("retry-after", "").isdigit():
            problem.retry_after = int(headers["retry-after"])
        return JSONResponse({**previous, **problem.model_dump(exclude_none=True)}, status,
                            headers=headers, media_type="application/problem+json")

    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"],
                       allow_headers=["Authorization", "Content-Type", "X-Document-Body"],
                       expose_headers=["Retry-After", "X-Chat-Error-Code"])

    for builder in (legacy.build_profile_router, legacy.build_assessment_packs_router,
                    legacy.build_assessments_router, legacy.build_actions_router,
                    legacy.build_admin_router, legacy.build_reviews_router,
                    legacy.build_enrichment_router, legacy.build_billing_router,
                    legacy.build_support_router, legacy.build_memar_router,
                    legacy.build_documents_router, legacy.build_coaching_router, legacy.build_chat_actions_router):
        app.include_router(builder(resolve_authenticated_principal, legacy._HISTORY_ERRORS,
                                   legacy._history_error))

    original = app.openapi

    def openapi():
        if app.openapi_schema:
            return app.openapi_schema
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Duplicate Operation ID.*")
            schema = original()
        components = schema.setdefault("components", {})
        problems_definition = ProblemDetailsContract.model_json_schema(ref_template="#/components/schemas/{model}")
        components.setdefault("schemas", {}).update(problems_definition.pop("$defs", {}))
        problems_definition["title"] = "ProblemDetails"
        components["schemas"]["ProblemDetails"] = problems_definition
        components["securitySchemes"] = {
            "BearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
            "SignedBFFAuth": {"type": "apiKey", "in": "header", "name": "Authorization",
                              "description": "BFF-Assertion signed request"}}
        typed_responses = {
            "/v1/profile": ProfileResponse,
            "/v1/actions": ActionList,
            "/v1/actions/{action_id}": ActionResponse,
        }
        for model in typed_responses.values():
            definition = model.model_json_schema(ref_template="#/components/schemas/{model}")
            components["schemas"].update(definition.pop("$defs", {}))
            components["schemas"][model.__name__] = definition
        def wire_schema(annotation):
            definition = TypeAdapter(annotation).json_schema(ref_template="#/components/schemas/{model}")
            components["schemas"].update(definition.pop("$defs", {}))
            return definition

        for path, methods in schema["paths"].items():
            for method, operation in methods.items():
                operation["tags"] = [path.split("/")[2]]
                operation["summary"] = method.upper() + " " + path
                operation["operationId"] = method + "_" + re.sub(r"[^a-zA-Z0-9]+", "_", path).strip("_")
                operation["security"] = [{"BearerAuth": []}, {"SignedBFFAuth": []}]
                if path in typed_responses:
                    model = typed_responses[path]
                    success = "201" if method == "post" else "200"
                    operation["responses"].pop("200", None)
                    operation["responses"][success] = {"description": "Successful response", "content": {
                        "application/json": {"schema": {"$ref": f"#/components/schemas/{model.__name__}"}}}}
                for name, annotation in QUERY_PARAMETERS.get((method, path), {}).items():
                    operation.setdefault("parameters", []).append({
                        "name": name, "in": "query", "required": name in REQUIRED_QUERY_PARAMETERS,
                        "schema": wire_schema(annotation),
                    })
                contract = CONTRACTS.get((method, path))
                if path == "/v1/actions" and method == "post":
                    contract = (ActionList, ActionInput | GenerateActions, 201)
                elif path == "/v1/actions/{action_id}":
                    contract = (ActionResponse, CompleteAction, 200)
                if path == "/v1/profile" and method == "post":
                    contract = (ProfileResponse, ProfileInput, 201)
                elif path == "/v1/worksheets/{worksheet_id}/to-actions":
                    contract = (ActionList, None, 200)
                if contract:
                    response_type, request_type, success = contract
                    operation["responses"].pop("200", None)
                    operation["responses"][str(success)] = {
                        "description": "Successful response", "content": {
                            "application/json": {"schema": wire_schema(response_type)}}}
                    if request_type is not None:
                        operation["requestBody"] = {"required": path not in ("/v1/reviews/request", "/v1/documents/drafts/{ident}/confirm",
                                                     "/v1/documents/drafts/{ident}/discard"), "content": {
                            "application/json": {"schema": wire_schema(request_type)}}}
                if path == "/v1/reviews/{review_id}/audio":
                    operation["responses"]["200"] = {"description": "Audio recording", "content": {
                        media: {"schema": {"type": "string", "format": "binary"}}
                        for media in ("audio/mpeg", "audio/mp4", "audio/ogg", "audio/wav")}}
                if path in ("/v1/documents/upload", "/v1/ledger/tabular/preview", "/v1/ledger/tabular/confirm"):
                    properties = {"file": {"type": "string", "format": "binary"}}
                    required = ["file"]
                    if path == "/v1/documents/upload":
                        properties["target_type"] = {"type": "string"}
                    elif path.endswith("/confirm"):
                        properties["selection"] = {"type": "string", "description": "JSON containing preview_id and selected row numbers"}
                        required.append("selection")
                    operation["requestBody"] = {"required": True, "content": {"multipart/form-data": {
                        "schema": {"type": "object", "properties": properties, "required": required}}}}
                if path == "/v1/specialist/reviews/{review_id}/audio/{kind}":
                    operation["requestBody"] = {"required": True, "content": {
                        media: {"schema": {"type": "string", "format": "binary"}}
                        for media in ("audio/mpeg", "audio/mp4", "audio/ogg", "audio/wav")}}
                for status, code in codes.items():
                    operation["responses"][str(status)] = {"description": code, "content": {
                        "application/problem+json": {"schema": {"$ref": "#/components/schemas/ProblemDetails"}}}}
        return schema

    app.openapi = openapi
    return app


app = create_app()
