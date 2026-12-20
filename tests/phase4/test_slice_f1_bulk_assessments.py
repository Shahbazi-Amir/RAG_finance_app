"""Bulk importer acceptance against an isolated native PostgreSQL 17 catalog."""
import csv
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from src.phase4.assessments.bulk_import import import_packs
from src.phase4.assessments.packs import PackForbidden
from src.phase4.release.migrations import run_migrations
from test_slice8_release_pack import postgres

ROOT = Path(__file__).resolve().parents[2]
JSON_TEMPLATE = ROOT / 'docs/phase4/ASSESSMENT_BULK_IMPORT_TEMPLATE.json'
CSV_TEMPLATE = ROOT / 'docs/phase4/ASSESSMENT_BULK_IMPORT_TEMPLATE.csv'
ACTOR = 'bulk-admin'


@pytest.fixture
def catalog_db(postgres):
    assert 170000 <= postgres.info.server_version < 180000
    roles = '''history_app history_dispatch_reporter history_dispatch_reconciler
        auth_mapper auth_sessions auth_revoker auth_reauth auth_trust_api
        auth_replay_cleaner auth_reset_issuer auth_reset_executor auth_reset_lookup
        auth_reset_idp_recorder auth_login_bootstrap auth_login_issuer
        auth_login_binder auth_login_reader auth_login_cleaner auth_login_claim_reader'''.split()
    for role in roles:
        postgres.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS').format(sql.Identifier(role)))
    for path in sorted((ROOT / 'infra/postgres/migrations').glob('*.up.sql')):
        if int(path.name[:3]) <= 17:
            postgres.execute(path.read_text())
    run_migrations(postgres)
    postgres.execute("INSERT INTO auth_l1.owners(owner_id) VALUES (%s), ('bulk-member')", (ACTOR,))
    org = postgres.execute("INSERT INTO coach_l1.organizations(name,slug) VALUES ('Bulk','bulk') RETURNING id").fetchone()[0]
    postgres.execute("INSERT INTO coach_l1.organization_members(org_id,user_id,role) VALUES (%s,%s,'admin'),(%s,'bulk-member','member')", (org, ACTOR, org))
    dsn = make_conninfo(postgres.info.dsn, user='history_app')
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as app:
        assert app.execute('SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user').fetchone() == {'rolsuper': False, 'rolbypassrls': False}
        yield postgres, app, dsn


def template():
    return json.loads(JSON_TEMPLATE.read_text())['packs']


def write_json(path, entries):
    path.write_text(json.dumps({'packs': entries}, ensure_ascii=False), encoding='utf-8')
    return path


def snapshot(conn):
    return tuple(conn.execute(sql.SQL('SELECT to_jsonb(t) FROM coach_l1.{} t ORDER BY 1').format(sql.Identifier(table))).fetchall()
                 for table in ('assessment_versions', 'assessment_categories', 'assessment_pack_audit'))


@pytest.mark.parametrize('kind', ['json', 'directory', 'csv'])
def test_dry_run_mixed_inputs(catalog_db, tmp_path, kind):
    admin, app, _ = catalog_db
    good, duplicate = template()
    invalid = deepcopy(good)
    invalid['pack_code'] = 'bad'
    invalid['hub']['chat_key'] = 'bad'
    invalid['questions_json'][0]['choices'] = {}
    entries = [good, duplicate, invalid, duplicate]
    if kind == 'json':
        path = write_json(tmp_path / 'mixed.json', entries)
    elif kind == 'directory':
        path = tmp_path / 'packs'
        path.mkdir()
        write_json(path / 'z.json', entries[2:])
        write_json(path / 'a.json', entries[:2])
    else:
        path = tmp_path / 'mixed.csv'
        with CSV_TEMPLATE.open(encoding='utf-8', newline='') as stream:
            reader = csv.DictReader(stream)
            rows = list(reader)
            fields = reader.fieldnames
        broken = {**rows[0], 'pack_code': 'bad', 'chat_key': 'bad', 'choice_1': ''}
        with path.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows([*rows, broken, rows[1]])
    before = snapshot(admin)
    report = import_packs(app, ACTOR, path)
    assert (report['total'], report['valid'], report['invalid'], report['duplicates']) == (4, 1, 1, 2), report
    assert report['items'][0]['pack_code'] == good['pack_code']
    assert report['items'][0]['status'] == 'would_create'
    assert report['created'] == 0
    assert snapshot(admin) == before
    with pytest.raises(PackForbidden):
        import_packs(app, 'bulk-member', path)
    applied = import_packs(app, ACTOR, path, dry_run=False)
    assert (applied['created'], applied['invalid'], applied['duplicates']) == (1, 1, 2)


def test_apply_versions_hub_and_publish_gate(catalog_db, tmp_path):
    admin, app, _ = catalog_db
    good, other = template()
    risk = next(pack for pack in json.loads((ROOT / 'src/phase4/domain/packs/memar.json').read_text()) if pack['pack_code'] == 'memar_risk_allocation')
    risk = {**risk, 'pack_code': 'bulk_risk', 'hub': {**good['hub'], 'chat_key': 'bulk_risk'}}
    path = write_json(tmp_path / 'batch.json', [good, other, risk])
    report = import_packs(app, ACTOR, path, dry_run=False)
    assert (report['created'], report['published'], report['publish_blocked']) == (3, 0, 1), report
    before = snapshot(admin)
    again = import_packs(app, ACTOR, path, dry_run=False)
    assert again['skipped_unchanged'] == 3 and snapshot(admin) == before
    published = import_packs(app, ACTOR, path, dry_run=False, publish=True)
    assert (published['created'], published['published'], published['publish_blocked']) == (0, 2, 1), published
    assert admin.execute("SELECT status FROM coach_l1.assessment_versions WHERE pack_code='bulk_risk'").fetchone() == ('draft',)
    assert admin.execute('SELECT category,level,estimated_minutes,priority,chat_key FROM coach_l1.assessment_categories WHERE pack_code=%s', (good['pack_code'],)).fetchone() == tuple(good['hub'][key] for key in ('category','level','estimated_minutes','priority','chat_key'))
    before = snapshot(admin)
    assert import_packs(app, ACTOR, path, dry_run=False, publish=True)['skipped_unchanged'] == 3
    assert snapshot(admin) == before
    old = admin.execute('SELECT to_jsonb(v) FROM coach_l1.assessment_versions v WHERE pack_code=%s', (good['pack_code'],)).fetchone()[0]
    changed = deepcopy(good)
    changed['title'] = 'سنجش تازهٔ بودجه‌بندی'
    changed_path = write_json(tmp_path / 'changed.json', [changed])
    preview = import_packs(app, ACTOR, changed_path)
    assert preview['items'][0]['existing_version'] == old['version_code']
    assert preview['items'][0]['status'] == 'would_create'
    assert snapshot(admin) == before
    assert import_packs(app, ACTOR, changed_path, dry_run=False, publish=True)['published'] == 1
    old_after = admin.execute('SELECT to_jsonb(v) FROM coach_l1.assessment_versions v WHERE id=%s', (old['id'],)).fetchone()[0]
    assert old_after == {**old, 'status': 'archived', 'is_active': False}
    assert admin.execute('SELECT count(*) FROM coach_l1.assessment_versions WHERE pack_code=%s', (good['pack_code'],)).fetchone()[0] == 2
    archived_replay = import_packs(app, ACTOR, path, dry_run=False, publish=True)
    assert archived_replay['created'] == 0 and archived_replay['publish_blocked'] == 2


def test_cli_templates_and_invalid(catalog_db, tmp_path, monkeypatch):
    admin, _, dsn = catalog_db
    monkeypatch.setenv('DB_APP_DSN', dsn)
    before = snapshot(admin)
    script = ROOT / 'scripts/phase4/import_assessment_packs.py'
    report_path = tmp_path / 'report.json'
    for path in (JSON_TEMPLATE, CSV_TEMPLATE):
        result = subprocess.run([sys.executable, str(script), '--input', str(path), '--dry-run', '--actor-owner-id', ACTOR,
                                 '--report-json', str(report_path)], capture_output=True, text=True, check=False)
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == json.loads(report_path.read_text())
        assert json.loads(result.stdout)['valid'] == 2
    bad = write_json(tmp_path / 'invalid.json', [{'pack_code': 'bad'}])
    result = subprocess.run([sys.executable, str(script), '--input', str(bad), '--actor-owner-id', ACTOR], capture_output=True, text=True)
    assert result.returncode != 0
    assert json.loads(result.stdout)['invalid'] == 1
    assert snapshot(admin) == before
    result = subprocess.run([sys.executable, str(script), '--input', str(CSV_TEMPLATE), '--apply', '--actor-owner-id', ACTOR], capture_output=True, text=True)
    assert result.returncode == 0 and json.loads(result.stdout)['created'] == 2
    result = subprocess.run([sys.executable, str(script), '--input', str(JSON_TEMPLATE), '--apply', '--actor-owner-id', ACTOR], capture_output=True, text=True)
    assert result.returncode == 0 and json.loads(result.stdout)['skipped_unchanged'] == 2
    risk = next(pack for pack in json.loads((ROOT / 'src/phase4/domain/packs/memar.json').read_text()) if pack['pack_code'] == 'memar_risk_allocation')
    risk = {**risk, 'pack_code': 'cli_risk', 'hub': {**template()[0]['hub'], 'chat_key': 'cli_risk'}}
    risk_path = write_json(tmp_path / 'risk.json', [risk])
    result = subprocess.run([sys.executable, str(script), '--input', str(risk_path), '--apply', '--publish', '--actor-owner-id', ACTOR], capture_output=True, text=True)
    assert result.returncode != 0 and json.loads(result.stdout)['publish_blocked'] == 1
    assert admin.execute("SELECT status FROM coach_l1.assessment_versions WHERE pack_code='cli_risk'").fetchone() == ('draft',)


def test_hundred_packs_and_collision(catalog_db, tmp_path):
    admin, app, _ = catalog_db
    original = template()[0]
    entries = [{**original, 'pack_code': f'bulk_{number}', 'hub': {**original['hub'], 'chat_key': f'bulk_{number}'}}
               for number in range(100)]
    path = write_json(tmp_path / 'hundred.json', entries)
    assert import_packs(app, ACTOR, path, dry_run=False)['created'] == 100
    before = snapshot(admin)
    assert import_packs(app, ACTOR, path, dry_run=False)['skipped_unchanged'] == 100
    collision = {**original, 'pack_code': 'collision', 'hub': {**original['hub'], 'chat_key': 'bulk_1'}}
    assert import_packs(app, ACTOR, write_json(tmp_path / 'collision.json', [collision]), dry_run=False)['invalid'] == 1
    assert snapshot(admin) == before
