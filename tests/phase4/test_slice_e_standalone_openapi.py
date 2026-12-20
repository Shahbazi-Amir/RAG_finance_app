import json
from contextlib import contextmanager
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from apps.api.standalone import create_app


class RecordingConnection:
    """History connection stand-in: records app.owner_id and closes the transaction."""

    def __init__(self, calls):
        self.calls = calls

    @contextmanager
    def transaction(self):
        yield

    def execute(self, query, values):
        self.calls.append((query, values))


@contextmanager
def recorded_connection(calls):
    yield RecordingConnection(calls)


def open_gate(claims):
    return {"gate": "open", "owner_id": claims["sub"]}


def test_export_matches():
    schema = create_app().openapi()
    assert schema["openapi"] == "3.1.0"
    assert schema == json.loads(Path("docs/phase4/openapi.json").read_text())
    operations = [op for methods in schema["paths"].values() for op in methods.values()]
    assert len({op["operationId"] for op in operations}) == len(operations)
    assert all(op["tags"] and op["security"] for op in operations)


def test_invalid_bearer_and_cors(monkeypatch):
    monkeypatch.setenv("PHASE4_CORS_ALLOWED_ORIGINS", "https://ui.example")
    client = TestClient(create_app())
    response = client.get("/v1/profile", headers={"Authorization": "Bearer invalid", "Origin": "https://ui.example"})
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"
    assert response.json()["trace_id"]
    assert response.headers["access-control-allow-origin"] == "https://ui.example"
    response = client.options("/v1/profile", headers={"Origin": "https://other.example", "Access-Control-Request-Method": "GET"})
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_bearer_owner_and_roles(monkeypatch):
    from contextlib import contextmanager
    from datetime import datetime, timedelta, timezone
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from apps.api.routers import profile

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    public = jwt.PyJWK.from_dict(jwk).key
    calls = []

    class Connection:
        @contextmanager
        def transaction(self):
            yield

        def execute(self, query, values):
            calls.append((query, values))

    @contextmanager
    def connect():
        yield Connection()

    def verify(token):
        return jwt.decode(token, public, algorithms=["RS256"], issuer="https://issuer.example",
                          audience="coach", options={"require": ["exp", "sub"]})

    def token(role, subject="alice", expired=False):
        expiry = datetime.now(timezone.utc) + timedelta(seconds=-30 if expired else 300)
        return jwt.encode({"iss": "https://issuer.example", "aud": "coach", "sub": subject,
                           "exp": expiry, "roles": [role]}, key, algorithm="RS256")

    monkeypatch.setattr(profile, "latest_snapshot", lambda conn, owner: None)
    client = TestClient(create_app(verifier=verify, history_connection=connect,
                                   owner_resolver=lambda claims: {"gate": "open", "owner_id": claims["sub"]}))
    for role, subject in (("member", "alice"), ("specialist", "bob"), ("admin", "carol")):
        response = client.get("/v1/profile", headers={"Authorization": "Bearer " + token(role, subject)})
        assert response.status_code == 200
        assert calls[-1] == ("SELECT set_config('app.owner_id', %s, true)", (subject,))
    assert client.get("/v1/admin/overview", headers={"Authorization": "Bearer " + token("member")}).status_code == 403
    assert client.get("/v1/profile", headers={"Authorization": "Bearer " + token("member", expired=True)}).status_code == 401


def test_signed_dispatch(monkeypatch):
    from apps.api.routers import profile

    def signed(request, raw, path, action):
        assert request.headers["authorization"] == "BFF-Assertion test"
        assert path == b"/v1/profile"
        return None, action({"conn": None, "owner": "owner"})

    monkeypatch.setattr(profile, "latest_snapshot", lambda conn, owner: None)
    response = TestClient(create_app(signed=signed)).get(
        "/v1/profile", headers={"Authorization": "BFF-Assertion test"})
    assert response.status_code == 200


def test_problem_statuses():
    from fastapi import HTTPException

    def signed(request, raw, path, operation):
        raise HTTPException(int(request.headers["x-test-status"]))

    client = TestClient(create_app(signed=signed))
    for status, code in ((422, "VALIDATION_ERROR"), (429, "QUOTA_EXCEEDED"),
                         (502, "UNUSABLE_RESPONSE"), (503, "TEMPORARY_UNAVAILABLE"),
                         (504, "TIMEOUT")):
        response = client.get("/v1/profile", headers={"x-test-status": str(status)})
        assert response.status_code == status
        assert response.headers["content-type"] == "application/problem+json"
        assert response.json()["code"] == code
        assert response.json()["trace_id"]
        assert response.json()["detail"]


def test_jwks_outage_maps_to_temporary_unavailable():
    def verify(token):
        raise jwt.PyJWKClientConnectionError("IDP_JWKS_UNAVAILABLE")

    response = TestClient(create_app(verifier=verify)).get(
        "/v1/profile", headers={"Authorization": "Bearer any-token"})
    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["code"] == "TEMPORARY_UNAVAILABLE"
    assert body["status"] == 503
    assert body["title"] == "Service Unavailable"
    assert body["detail"] == "Identity provider temporarily unavailable"
    assert body["trace_id"]
    assert "www-authenticate" not in response.headers


@pytest.mark.parametrize("claims", [
    {"sub": "alice"},
    {"sub": "alice", "realm_access": None},
    {"sub": "alice", "realm_access": "admin"},
    {"sub": "alice", "realm_access": []},
    {"sub": "alice", "realm_access": {"roles": None}},
    {"sub": "alice", "realm_access": {"roles": "admin"}},
    {"sub": "alice", "realm_access": {"roles": [1, None, ""]}},
    {"sub": "alice", "roles": "admin"},
    {"sub": "alice", "roles": {"admin": True}},
])
def test_realm_access_guard_is_fail_closed(claims):
    response = TestClient(create_app(verifier=lambda token: claims)).get(
        "/v1/profile", headers={"Authorization": "Bearer token"})
    assert response.status_code == 403
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "FORBIDDEN"
    assert response.json()["detail"] == "Role required"


def test_realm_roles_grant_authenticated_access(monkeypatch):
    from apps.api.routers import profile

    monkeypatch.setattr(profile, "latest_snapshot", lambda conn, owner: None)
    calls = []
    client = TestClient(create_app(
        verifier=lambda token: {"sub": "alice", "realm_access": {"roles": ["member"]}},
        history_connection=lambda: recorded_connection(calls), owner_resolver=open_gate))
    response = client.get("/v1/profile", headers={"Authorization": "Bearer token"})
    assert response.status_code == 200
    assert calls == [("SELECT set_config('app.owner_id', %s, true)", ("alice",))]


def test_qa_bank_is_authenticated_route(monkeypatch):
    from src.phase4.enrichment import service

    monkeypatch.setattr(service, "bank", lambda conn, query: {"items": [], **query})
    monkeypatch.setattr(service, "manage",
                        lambda conn, operation, item_id=None, payload=None: {"allowed": True})
    for role in ("user", "member", "advisor", "specialist", "hr_viewer"):
        claims = {"sub": "alice", "realm_access": {"roles": [role]}}
        client = TestClient(create_app(verifier=lambda token, claims=claims: claims,
                                       history_connection=lambda: recorded_connection([]),
                                       owner_resolver=open_gate))
        response = client.get("/v1/qa-bank?q=budget", headers={"Authorization": "Bearer token"})
        assert response.status_code == 200
        assert response.json() == {"items": [], "q": "budget"}
        assert client.get("/v1/admin/enrichment/drafts",
                          headers={"Authorization": "Bearer token"}).status_code == 403
    admin = {"sub": "alice", "realm_access": {"roles": ["admin"]}}
    client = TestClient(create_app(verifier=lambda token: admin,
                                   history_connection=lambda: recorded_connection([]),
                                   owner_resolver=open_gate))
    assert client.get("/v1/qa-bank", headers={"Authorization": "Bearer token"}).status_code == 200
    assert client.get("/v1/admin/enrichment/drafts",
                      headers={"Authorization": "Bearer token"}).status_code == 200
    client = TestClient(create_app(
        verifier=lambda token: {"sub": "alice", "realm_access": {"roles": ["authenticated"]}}))
    assert client.get("/v1/qa-bank", headers={"Authorization": "Bearer token"}).status_code == 403


def test_problem_detail_is_preserved():
    from fastapi import HTTPException
    from fastapi.responses import JSONResponse

    def signed(request, raw, path, operation):
        raise HTTPException(403, "Role required")

    app = create_app(signed=signed)
    app.add_api_route("/v1/legacy-error", lambda: JSONResponse(
        {"error": {"category": "authorization", "code": "AUTH_REQUIRED",
                   "message": "Authentication required."}}, 401))
    app.add_api_route("/v1/validation-error", lambda: JSONResponse(
        {"detail": [{"loc": ["body", "q"], "msg": "field required"}, "noise"]}, 422))
    client = TestClient(app)

    forbidden = client.get("/v1/profile")
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"] == "Role required"

    legacy = client.get("/v1/legacy-error")
    assert legacy.status_code == 401
    assert legacy.json()["detail"] == "Authentication required."
    assert legacy.json()["error"]["code"] == "AUTH_REQUIRED"

    invalid = client.get("/v1/validation-error")
    assert invalid.status_code == 422
    assert invalid.json()["detail"]
    assert invalid.json()["fields"] == [{"location": ["body", "q"], "message": "field required"}]

    missing = client.get("/v1/not-a-route")
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND"
    assert missing.json()["detail"] == "Not Found"



def test_every_success_has_typed_schema():
    spec = create_app().openapi()
    definitions = spec['components']['schemas']

    def typed(schema):
        if '$ref' in schema:
            return typed(definitions[schema['$ref'].split('/')[-1]])
        for union in ('anyOf', 'oneOf'):
            if union in schema:
                return bool(schema[union]) and all(typed(item) for item in schema[union])
        if schema.get('type') == 'array':
            return typed(schema['items'])
        if schema.get('type') == 'object':
            return bool(schema.get('properties'))
        return schema.get('type') in ('string', 'integer', 'number', 'boolean', 'null')

    for path, methods in spec['paths'].items():
        for method, operation in methods.items():
            if 'requestBody' in operation:
                assert all(typed(media['schema']) for media in operation['requestBody']['content'].values()), (method, path)
            for code, response in operation['responses'].items():
                if code.startswith('2'):
                    assert response['content'], (method, path)
                    assert all(typed(media['schema']) for media in response['content'].values()), (method, path)


@pytest.mark.parametrize(("mode", "host", "reason"), [
    ("production", "127.0.0.1", "DEPLOY_MODE=production"),
    ("development", "0.0.0.0", "only binds to 127.0.0.1"),
])
def test_local_launcher_rejects_unsafe_launch(monkeypatch, mode, host, reason):
    from subprocess import run
    from sys import executable

    monkeypatch.setenv("DEPLOY_MODE", mode)
    schema = Path("docs/phase4/openapi.json")
    before = schema.read_bytes()
    result = run([executable, "scripts/phase4/run_standalone_local.py", "--host", host, "--print-dev-token"],
                 capture_output=True, text=True, timeout=5)
    assert result.returncode == 2
    assert reason in result.stderr
    assert result.stdout == ""
    assert schema.read_bytes() == before
