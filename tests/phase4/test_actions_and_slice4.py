from contextlib import contextmanager, nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from apps.api import product_session_api
from src.phase4.actions.service import create_actions


def test_020_uses_owner_fk_forced_rls_and_completion_constraints():
    migrations = Path(__file__).resolve().parents[2] / "infra/postgres/migrations"
    up = " ".join((migrations / "020_action_tasks.up.sql").read_text().split())
    down = (migrations / "020_action_tasks.down.sql").read_text()
    assert "user_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE" in up
    for clause in ("ENABLE", "FORCE"):
        assert f"ALTER TABLE coach_l1.action_tasks {clause} ROW LEVEL SECURITY" in up
    predicate = "(user_id = NULLIF(current_setting('app.owner_id',true),''))"
    assert f"USING {predicate} WITH CHECK {predicate}" in up
    assert "CHECK (is_completed = (completed_at IS NOT NULL))" in up
    assert "UNIQUE (user_id, suggestion_key)" in up
    assert "GRANT UPDATE (is_completed, completed_at, updated_at)" in up
    assert "DROP TABLE IF EXISTS coach_l1.action_tasks;" in down


@pytest.mark.parametrize(("gaps", "assessment_status", "count", "expected_sources"), [
    (None, None, 3, {"suggestion"}),
    ({"installment_reduction_toman": 4}, None, 4, {"profile"}),
    (None, "قرمز", 4, {"assessment"}),
    ({"installment_reduction_toman": 4, "monthly_savings_shortfall_toman": 1,
      "emergency_fund_shortfall_toman": 10}, "زرد", 5, {"profile", "assessment"}),
])
def test_suggestions_use_last_private_results_and_do_not_duplicate(gaps, assessment_status, count, expected_sources):
    conn = Mock()
    stored = {}

    def execute(query, params):
        if "FROM coach_l1.financial_snapshots" in query:
            assert params == ("owner-a",)
            assert "ORDER BY id DESC LIMIT 1" in query
            row = {"computed_metrics": {"gaps": gaps}} if gaps is not None else None
        elif "FROM coach_l1.assessment_attempts" in query:
            assert params == ("owner-a",)
            assert "status = 'submitted'" in query
            row = {"computed_result_json": {"status": assessment_status}} if assessment_status else None
        elif query.startswith("INSERT"):
            owner, ident, title, category, priority, source, key = params
            assert owner == "owner-a"
            assert "ON CONFLICT (user_id, suggestion_key) DO NOTHING" in query
            row = stored.setdefault(key, {"id": ident, "title": title, "category": category,
                                          "priority": priority, "source": source, "is_completed": False})
        else:
            assert params == ("owner-a",)
            return Mock(fetchall=lambda: list(stored.values()))
        return Mock(fetchone=lambda: row)

    conn.execute.side_effect = execute
    first = create_actions(conn, "owner-a", {"generate": True})
    assert len(first) == count
    assert {item["source"] for item in first} == expected_sources
    first[0]["is_completed"] = True
    assert create_actions(conn, "owner-a", {"generate": True}) == first


def test_action_routes_require_signed_session():
    with TestClient(product_session_api.app) as client:
        for response in (client.get("/v1/actions"), client.post("/v1/actions", json={}),
                         client.patch("/v1/actions/"+"a"*32, json={"is_completed": True})):
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"


def test_action_crud_checks_owner_and_exact_patch_body(monkeypatch):
    conn = Mock()
    assertion_owner = "owner-a"
    signed = []
    verifier = Mock()
    monkeypatch.setattr(product_session_api, "_config", lambda: verifier)
    monkeypatch.setattr(product_session_api, "_conn", lambda _: nullcontext(conn))
    monkeypatch.setattr(product_session_api, "session_ref_digest", lambda _: "digest")
    monkeypatch.setattr(product_session_api, "assertion_from_asgi_headers", lambda _: "test-assertion")

    @contextmanager
    def admit(connection, **request):
        assert connection is conn
        signed.append(request)
        yield assertion_owner

    monkeypatch.setattr(product_session_api, "protected_transaction", admit)
    stored = {}

    def execute(query, params):
        if query.startswith("INSERT"):
            owner, ident, title, category, priority, source, key = params
            assert key is None
            row = {"id": ident, "title": title, "category": category, "priority": priority,
                   "source": source, "is_completed": False, "completed_at": None}
            stored[owner, ident] = row
            return Mock(fetchone=lambda: row)
        if query.startswith("UPDATE"):
            completed, date_flag, touch_flag, owner, ident = params
            assert (completed, date_flag, touch_flag) == (completed,) * 3
            assert "WHERE user_id = %s AND id = %s" in query
            row = stored.get((owner, ident))
            if row:
                row.update(is_completed=completed,
                           completed_at="2026-12-10T00:00:00Z" if completed else None)
            return Mock(fetchone=lambda: row)
        assert "WHERE user_id = %s" in query
        return Mock(fetchall=lambda: [row for (owner, _), row in stored.items() if owner == params[0]])

    conn.execute.side_effect = execute
    body = {"title": "ثبت هزینه‌ها", "category": "budget", "priority": "high", "source": "manual"}
    with TestClient(product_session_api.app) as client:
        response = client.post("/v1/actions", json=body)
        assert response.status_code == 201
        created = response.json()["items"][0]
        path = "/v1/actions/" + created["id"]
        assert client.get("/v1/actions").json() == {"items": [created]}
        patch = client.patch(path, content=b'{"is_completed":true}', headers={"Content-Type": "application/json"})
        assert patch.status_code == 200 and patch.json()["item"]["completed_at"]
        assert patch.headers["cache-control"] == "no-store"
        assert signed[-1]["method"] == "PATCH"
        assert signed[-1]["raw_path"] == path.encode()
        assert signed[-1]["body"] == b'{"is_completed":true}'
        assert client.patch(path, json={"is_completed": 1}).status_code == 422
        assert client.patch(path, json={"is_completed": False}).json()["item"]["completed_at"] is None
        assertion_owner = "owner-b"
        assert client.get("/v1/actions").json() == {"items": []}
        assert client.patch(path, json={"is_completed": True}).status_code == 404
        assert client.post("/v1/actions", json={**body, "user_id": "owner-a"}).status_code == 422
