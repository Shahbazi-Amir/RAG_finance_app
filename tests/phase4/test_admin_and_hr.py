from contextlib import contextmanager, nullcontext
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from apps.api import product_session_api


_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra/postgres/migrations"


def test_021_up_down_rls_and_aggregate_guard():
    up = " ".join((_MIGRATIONS / "021_admin_and_b2b_hr.up.sql").read_text().split())
    down = " ".join((_MIGRATIONS / "021_admin_and_b2b_hr.down.sql").read_text().split())
    for name in ("organizations", "organization_members", "system_settings"):
        table = "coach_l1." + name
        assert f"CREATE TABLE IF NOT EXISTS {table}" in up
        for action in ("ENABLE", "FORCE"):
            assert f"ALTER TABLE {table} {action} ROW LEVEL SECURITY" in up
        assert f"DROP TABLE IF EXISTS {table};" in down
    assert up.count("REFERENCES auth_l1.owners(owner_id)") == 3
    assert "DEFAULT 5 CHECK (k_anonymity_min >= 5)" in up
    assert "PRIMARY KEY (org_id, user_id)" in up
    assert "USING (user_id = NULLIF(current_setting('app.owner_id',true),''))" in up
    assert "m.org_id = id AND m.user_id" in up
    assert "HAVING COUNT(*) >= 5 AND COUNT(*) >= minimum" in up
    assert "AND m.role IN ('hr_viewer', 'admin') AND (requested_org IS NULL OR o.slug = requested_org)" in up
    assert "GRANT SELECT ON coach_l1.organizations, coach_l1.organization_members TO history_app" in up
    assert "REVOKE ALL ON FUNCTION coach_l1.coach_hr_report(text) FROM PUBLIC" in up
    assert "SET search_path = pg_catalog" in up
    assert down.index("DROP POLICY IF EXISTS member_only") < down.index("DROP TABLE IF EXISTS coach_l1.organization_members")


@pytest.fixture
def signed_api(monkeypatch):
    conn = Mock()
    verifier = Mock()
    caller = {"id": "member"}
    authenticated = []
    grants = {
        "member": {"admin": False, "organizations": []},
        "admin": {"admin": True, "organizations": [{"slug": "one", "name": "سازمان یک"}]},
        "hr": {"admin": False, "organizations": [{"slug": "one", "name": "سازمان یک"}]},
    }
    settings = {}
    membership = {"user_id": "member", "org_slug": "one", "role": "member", "is_active": True}
    report = {"suppressed": True, "min_required": 5}

    @contextmanager
    def admit(connection, **request):
        assert connection is conn
        authenticated.append((caller["id"], request))
        yield caller["id"]

    def execute(query, params=()):
        owner = caller["id"]
        if "coach_access()" in query:
            result = grants[owner]
        elif "coach_admin_overview" in query:
            assert owner == "admin"
            result = {"users": 3, "profiles": 2, "submitted_assessments": 1, "action_completion_rate": 40,
                      "knowledge_sources": settings.get("knowledge_sources", {"status": "unconfigured"})}
        elif "coach_admin_users" in query:
            assert params == ("cursor-1",)
            result = {"items": [{"user_id": "member", "memberships": [membership]}], "next_cursor": None}
        elif "coach_update_member" in query:
            ident, org, role, active = params
            assert ident == "member" and org == "one"
            if role is not None:
                membership["role"] = role
            if active is not None:
                membership["is_active"] = active
            result = membership
        elif "coach_admin_settings" in query:
            if params[0] is not None:
                settings.update(json.loads(params[0]))
            result = settings
        else:
            assert "coach_hr_report" in query
            result = report if params == ("one",) else None
        return Mock(fetchone=lambda: {"result": result})

    conn.execute.side_effect = execute
    monkeypatch.setattr(product_session_api, "_config", lambda: verifier)
    monkeypatch.setattr(product_session_api, "_conn", lambda _: nullcontext(conn))
    monkeypatch.setattr(product_session_api, "session_ref_digest", lambda _: "digest")
    monkeypatch.setattr(product_session_api, "assertion_from_asgi_headers", lambda _: "test-assertion")
    monkeypatch.setattr(product_session_api, "protected_transaction", admit)
    return caller, report, authenticated, conn


def test_management_requires_signature():
    with TestClient(product_session_api.app) as client:
        for path in ("/v1/coach-access", "/v1/admin/overview", "/v1/hr/report"):
            response = client.get(path)
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"


def test_member_and_hr_cannot_use_admin_endpoints(signed_api):
    caller, _, _, conn = signed_api
    with TestClient(product_session_api.app) as client:
        assert client.get("/v1/coach-access").json() == {"admin": False, "organizations": []}
        assert client.get("/v1/hr/report").status_code == 403
        for actor in ("member", "hr"):
            caller["id"] = actor
            for method, path in (("GET", "overview"), ("GET", "users"), ("GET", "settings"),
                                 ("PUT", "settings"), ("PATCH", "users/member")):
                options = {} if method == "GET" else {"json": {}}
                response = client.request(method, "/v1/admin/" + path, **options)
                assert response.status_code == 403
                assert response.json() == {"error": "FORBIDDEN"}
                assert response.headers["cache-control"] == "no-store"
    assert all("coach_access()" in call.args[0] for call in conn.execute.call_args_list)


def test_admin_settings_member_roles_and_activity(signed_api):
    caller, _, signed, _ = signed_api
    caller["id"] = "admin"
    with TestClient(product_session_api.app) as client:
        path = "/v1/admin/users/member"
        assert client.get("/v1/admin/overview").json()["users"] == 3
        assert client.get("/v1/admin/users?cursor=cursor-1").json()["items"][0]["user_id"] == "member"
        assert client.patch(path, json={"org_slug": "one", "is_active": False}).json()["is_active"] is False
        response = client.patch(path, json={"org_slug": "one", "is_active": True, "role": "hr_viewer"})
        assert response.json() == {"user_id": "member", "org_slug": "one", "role": "hr_viewer", "is_active": True}
        assert signed[-1][1]["method"] == "PATCH"
        assert signed[-1][1]["raw_path"] == path.encode()
        assert client.patch(path, json={"org_slug": "one", "is_active": 1}).status_code == 422
        assert client.get("/v1/admin/settings").json() == {}
        settings = {"threshold_version": "1.1.0", "knowledge_sources": {"label": "منابع", "status": "ready"}}
        assert client.put("/v1/admin/settings", json=settings).json() == settings
        assert client.get("/v1/admin/settings").json() == settings
        assert client.get("/v1/admin/overview").json()["knowledge_sources"] == settings["knowledge_sources"]
        assert client.put("/v1/admin/settings", json={"unexpected": True}).status_code == 422


@pytest.mark.parametrize("role", ["hr", "admin"])
def test_hr_releases_only_group_data_after_guard_and_denies_other_orgs(signed_api, role):
    caller, report, signed, _ = signed_api
    caller["id"] = role
    with TestClient(product_session_api.app) as client:
        assert client.get("/v1/hr/report?org=other").status_code == 403
        response = client.get("/v1/hr/report?org=one")
        assert response.json() == {"suppressed": True, "min_required": 5}
        assert response.headers["cache-control"] == "no-store"
        assert signed[-1][1]["raw_query"] == b"org=one"
        report.clear()
        report.update(suppressed=False, participation_rate=83.3, average_score=67,
                      distribution={"green": 40, "yellow": 40, "red": 20}, priorities=["debt"])
        response = client.get("/v1/hr/report?org=one")
        assert response.json() == report
        assert set(response.json()) == {"suppressed", "participation_rate", "average_score", "distribution", "priorities"}
        assert client.get("/v1/hr/report?org=one&org=other").status_code == 422
