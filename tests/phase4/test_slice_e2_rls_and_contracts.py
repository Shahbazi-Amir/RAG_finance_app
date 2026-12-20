"""Standalone bearer requests against the isolated native PostgreSQL fixture."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jsonschema import Draft202012Validator
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from apps.api.standalone import create_app
from src.phase4.release.migrations import run_migrations
from test_slice8_release_pack import postgres


@pytest.fixture
def standalone_client(postgres, monkeypatch):
    assert 170000 <= postgres.info.server_version < 180000
    roles = '''history_app history_dispatch_reporter history_dispatch_reconciler
        auth_mapper auth_sessions auth_revoker auth_reauth auth_trust_api
        auth_replay_cleaner auth_reset_issuer auth_reset_executor auth_reset_lookup
        auth_reset_idp_recorder auth_login_bootstrap auth_login_issuer
        auth_login_binder auth_login_reader auth_login_cleaner auth_login_claim_reader'''.split()
    for role in roles:
        postgres.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS').format(sql.Identifier(role)))
    for path in sorted(Path('infra/postgres/migrations').glob('*.up.sql')):
        if int(path.name[:3]) <= 17:
            postgres.execute(path.read_text())
    run_migrations(postgres)
    # Same grants as infra/nb23-v4/test_signed_idle_db.sh.
    postgres.execute("GRANT USAGE ON SCHEMA auth_l1 TO history_app; "
                     "GRANT EXECUTE ON FUNCTION auth_l1.admit_session_fenced(text,text,bigint,integer), "
                     "auth_l1.consume_service_assertion(text,bigint) TO history_app")
    from psycopg.conninfo import make_conninfo
    monkeypatch.setenv('DB_APP_DSN', make_conninfo(postgres.info.dsn, user='history_app'))
    monkeypatch.setenv('AUTH_MAPPER_DSN', make_conninfo(postgres.info.dsn, user='auth_mapper'))
    monkeypatch.delenv('PHASE4_PAYMENT_MERCHANT_CODE', raising=False)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    issuer = 'https://test.example'

    def verify(token):
        return jwt.decode(token, key.public_key(), algorithms=['RS256'], issuer=issuer, audience='coach',
                          options={'require': ['iss', 'sub', 'aud', 'exp']})

    def headers(subject, role='member'):
        token = jwt.encode({'sub': subject, 'iss': issuer, 'aud': 'coach', 'roles': [role],
                            'exp': datetime.now(timezone.utc) + timedelta(minutes=5)}, key, algorithm='RS256')
        return {'Authorization': 'Bearer ' + token}

    app = create_app(verifier=verify)
    contract = app.openapi()

    def check_wire(response):
        if not 200 <= response.status_code < 300:
            return
        import re
        method = response.request.method.lower()
        path = response.request.url.path
        template = next(template for template, methods in contract['paths'].items()
                        if method in methods and re.fullmatch(re.sub(r'\{[^}]+\}', r'[^/]+', template), path))
        operation = contract['paths'][template][method]
        media = operation['responses'][str(response.status_code)]['content']['application/json']
        schema = {'components': contract['components'], **media['schema']}
        response.read()
        Draft202012Validator(schema).validate(response.json())

    with TestClient(app) as client:
        client.event_hooks['response'].append(check_wire)
        yield client, headers, postgres


def test_bearer_owner_isolation(standalone_client):
    client, headers, conn = standalone_client
    a, b = headers('owner_a'), headers('owner_b')
    profile = dict(monthly_income=20, monthly_expenses=10, monthly_installments=4,
                   emergency_fund=42, currency_input_unit='toman')
    assert client.post('/v1/profile', headers=a, json=profile).status_code == 201
    assert client.get('/v1/profile', headers=b).json() == {'snapshot': None}
    transaction = dict(direction='expense', amount_toman=2500, occurred_at='2025-03-01T00:00')
    created = client.post('/v1/ledger', headers=a, json=transaction)
    assert created.status_code == 201, created.text
    path = '/v1/ledger/' + created.json()['id']
    assert client.get('/v1/ledger', headers=b).json() == {'items': []}
    assert client.put(path, headers=b, json=transaction).status_code == 404
    assert client.delete(path, headers=b).status_code == 404
    assessment = client.get('/v1/assessments/active', headers=a).json()['assessment']
    draft = dict(version_code=assessment['version_code'], revision=0, answers={})
    assert client.put('/v1/assessments/draft', headers=a, json=draft).status_code == 200
    assert client.get('/v1/assessments/draft', headers=b).json() == {'draft': None}
    assert client.put('/v1/assessments/draft', headers=b, json={**draft, 'revision': 1}).status_code == 409
    case = client.post('/v1/reviews/consultation', headers=a, json={
        'key': str(uuid4()), 'question': 'budget', 'concern': 'debt'})
    assert case.status_code in (200, 201), case.text
    package = '/v1/reviews/' + case.json()['case_code'] + '/package'
    assert client.get(package, headers=a).status_code == 200
    assert client.get(package, headers=b).status_code in (403, 404)
    ticket = dict(subject='support', category='billing', message='private')
    created = client.post('/v1/support/tickets', headers=a, json=ticket)
    assert created.status_code == 201, created.text
    path = '/v1/support/tickets/' + created.json()['id']
    assert client.get('/v1/support/tickets', headers=b).json() == []
    assert client.get(path, headers=b).status_code == 404
    assert client.patch(path, headers=b, json=ticket).status_code == 404
    order = client.post('/v1/billing/payments', headers=a, json={
        'request_key': str(uuid4()), 'plan_code': 'education'})
    assert order.status_code == 201, order.text
    path = '/v1/billing/payments/' + order.json()['id'] + '/callback'
    callback = {'authority': order.json()['authority']}
    assert client.get('/v1/billing/payments', headers=b).json() == []
    assert client.post(path, headers=b, json=callback).status_code == 404
    assert client.post(path, headers=a, json=callback).status_code == 200
    from apps.api.standalone import connection
    from src.phase4.billing.service import consume_usage

    owners = dict(conn.execute("SELECT subject, owner_id FROM auth_l1.identity_links WHERE subject IN ('owner_a','owner_b')").fetchall())
    with connection('DB_APP_DSN', 'history_app') as db, db.transaction():
        db.execute("SELECT set_config('app.owner_id', %s, true)", (owners['owner_a'],))
        consume_usage(db, 'e2-usage', questions=1, tokens=3)
    with connection('DB_APP_DSN', 'history_app') as db, db.transaction():
        db.execute("SELECT set_config('app.owner_id', %s, true)", (owners['owner_b'],))
        # No owner predicate: these are enforced by PostgreSQL's policies themselves.
        for table in ('financial_snapshots', 'transaction_ledger', 'assessment_attempts'):
            assert db.execute(sql.SQL('SELECT * FROM coach_l1.{}').format(sql.Identifier(table))).fetchall() == []
        assert db.execute('UPDATE coach_l1.transaction_ledger SET amount_toman=1').rowcount == 0
        assert db.execute('DELETE FROM coach_l1.transaction_ledger').rowcount == 0
    usage_b = client.get('/v1/billing/usage', headers=b).json()
    usage_a = client.get('/v1/billing/usage', headers=a).json()
    assert (usage_b['plan']['code'], usage_b['questions'], usage_b['tokens']) == ('basic', 0, 0)
    assert (usage_a['plan']['code'], usage_a['questions'], usage_a['tokens']) == ('education', 1, 3)
    for path in ('/v1/profile/memar-summary', '/v1/worksheets', '/v1/documents', '/v1/learning',
                 '/v1/learning/courses', '/v1/learning/preferences', '/v1/assessments/packs',
                 '/v1/assessments/hub', '/v1/qa-bank', '/v1/actions', '/v1/coach-access', '/v1/billing/plans'):
        assert client.get(path, headers=a).status_code == 200, path
    for table in ('financial_snapshots', 'transaction_ledger', 'assessment_attempts',
                  'consultation_packages', 'support_tickets', 'payment_orders', 'usage_meters'):
        assert conn.execute('SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid=%s::regclass',
                            ('coach_l1.' + table,)).fetchone() == (True, True)


def test_bearer_roles_and_sql_memberships(standalone_client):
    client, headers, conn = standalone_client
    routes = {'admin': '/v1/admin/overview', 'specialist': '/v1/specialist/reviews', 'hr_viewer': '/v1/hr/report'}
    for role, path in routes.items():
        assert client.get(path, headers=headers('member')).status_code == 403
        assert client.get(path, headers=headers(role, role)).status_code == 403
    org = conn.execute("INSERT INTO coach_l1.organizations(name,slug) VALUES ('Test','test') RETURNING id").fetchone()[0]
    for role, path in routes.items():
        owner = conn.execute('SELECT owner_id FROM auth_l1.identity_links WHERE subject=%s', (role,)).fetchone()[0]
        conn.execute('INSERT INTO coach_l1.organization_members(org_id,user_id,role) VALUES (%s,%s,%s)', (org, owner, role))
        assert client.get(path, headers=headers(role, role)).status_code == 200
    for path in ('/v1/admin/settings', '/v1/admin/users', '/v1/admin/assessment-packs',
                 '/v1/admin/enrichment/drafts', '/v1/admin/enrichment/queue', '/v1/admin/enrichment/index-sync',
                 '/v1/admin/support/tickets'):
        assert client.get(path, headers=headers('admin', 'admin')).status_code == 200, path
    assert client.get('/v1/specialist/enrichment/drafts', headers=headers('specialist', 'specialist')).status_code == 200
    assert client.get('/v1/specialist/enrichment/drafts', headers=headers('member')).status_code == 403


def test_signed_bff_and_bearer_share_owner_boundary(standalone_client, monkeypatch):
    import hashlib
    import time
    from cryptography.hazmat.primitives import serialization
    from apps.api import product_session_api as legacy
    from apps.api.standalone import connection
    from src.phase3.auth.service_proof import BFFServiceVerifier
    from src.phase3.storage.postgres.auth_session import issue
    from psycopg.conninfo import make_conninfo

    client, headers, conn = standalone_client
    a, b = headers('signed-a'), headers('signed-b')
    profile = dict(monthly_income=20, monthly_expenses=10, monthly_installments=4,
                   emergency_fund=42, currency_input_unit='toman')
    assert client.post('/v1/profile', headers=a, json=profile).status_code == 201
    assert client.get('/v1/profile', headers=b).status_code == 200
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    issuer, audience = 'urn:test:bff', 'urn:test:api'
    verifier = BFFServiceVerifier(issuer=issuer, audience=audience, public_keys={'test': public})
    monkeypatch.setattr(legacy, '_config', lambda: verifier)
    monkeypatch.setattr(legacy, '_conn', lambda operation: connection('DB_APP_DSN', 'history_app'))
    monkeypatch.setenv('E2_SESSION_DSN', make_conninfo(conn.info.dsn, user='auth_sessions'))

    def signed_headers(subject, method='GET', path='/v1/profile', body=b''):
        owner = conn.execute('SELECT owner_id FROM auth_l1.identity_links WHERE subject=%s', (subject,)).fetchone()[0]
        with connection('E2_SESSION_DSN', 'auth_sessions') as sessions:
            session = issue(sessions, owner, 0, idle_seconds=60, absolute_seconds=300)
        now = int(time.time())
        claims = dict(iss=issuer, aud=audience, iat=now, nbf=now, exp=now+20,
                      jti=uuid4().hex, method=method, raw_path_sha256=hashlib.sha256(path.encode()).hexdigest(),
                      raw_query_sha256=hashlib.sha256(b'').hexdigest(), body_sha256=hashlib.sha256(body).hexdigest(),
                      body_len=len(body), session_ref=session.opaque, owner_id=owner, epoch=session.epoch,
                      generation=session.generation)
        token = jwt.encode(claims, key, algorithm='RS256', headers={'kid': 'test', 'typ': 'JWT'})
        return {'Authorization': 'BFF-Assertion ' + token}

    signed_a, signed_b = signed_headers('signed-a'), signed_headers('signed-b')
    result = client.get('/v1/profile', headers=signed_a)
    assert result.status_code == 200, result.text
    assert result.json() == client.get('/v1/profile', headers=a).json()
    assert client.get('/v1/profile', headers=signed_b).json() == {'snapshot': None}
    assert client.get('/v1/profile', headers=signed_a).status_code == 401

    transaction = dict(direction='income', amount_toman=1000, occurred_at='2025-03-01T00:00')
    created = client.post('/v1/ledger', headers=a, json=transaction)
    assert created.status_code == 201
    ledger = '/v1/ledger'
    assert client.get(ledger, headers=signed_headers('signed-a', path=ledger)).json() == {'items': [created.json()]}
    assert client.get(ledger, headers=signed_headers('signed-b', path=ledger)).json() == {'items': []}
    path = ledger + '/' + created.json()['id']
    assert client.delete(path, headers=signed_headers('signed-b', 'DELETE', path)).status_code == 404
    assert client.get(ledger, headers=a).json() == {'items': [created.json()]}

    memory = '/v1/profile/memory'
    body = b'{"occupation":"teacher"}'
    result = client.put(memory, headers=signed_headers('signed-a', 'PUT', memory, body), content=body)
    assert result.status_code == 200, result.text
    assert client.get(memory, headers=a).json()['occupation'] == 'teacher'
    assert client.get(memory, headers=signed_headers('signed-b', path=memory)).json()['revision'] == 0
    assert client.delete(memory + '/occupation', headers=signed_headers('signed-b', 'DELETE', memory + '/occupation')).status_code == 200
    assert client.get(memory, headers=a).json()['occupation'] == 'teacher'
