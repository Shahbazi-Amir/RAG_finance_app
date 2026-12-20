from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile

import psycopg
import pytest

from infra.phase4.deploy_config import config, prepare
from scripts.phase4.seed_ephemeral_test_data import ORG_HIGH, ORG_LOW
from src.phase4.release.acceptance import AcceptanceError, verify_test_checkout
from src.phase4.release.migrations import run_migrations
from src.phase4.release.pack import PackError, REQUIRED_MEMBERS, verify_pack
from test_slice8_release_pack import postgres  # noqa: F401


ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "infra/phase4"
SCRIPTS = ROOT / "scripts/phase4"


@pytest.mark.parametrize("name", ["bootstrap_server", "deploy_common", "build_transfer_bundle", "teardown_server"])
def test_shell_script_parses_and_is_executable(name):
    script = SCRIPTS / f"{name}.sh"
    subprocess.run(["bash", "-n", script], check=True)
    assert script.stat().st_mode & stat.S_IXUSR


@pytest.mark.parametrize("mode,url", [("ip_test", "http://192.0.2.10"), ("production", "https://ragfinance.ir")])
def test_config_and_reverse_proxy_are_mode_specific(tmp_path, mode, url):
    env_file = tmp_path / "deployment.env"
    example = (INFRA / ".env.phase4.example").read_text()
    if mode == "production":
        example = example.replace("DEPLOY_MODE=ip_test", "DEPLOY_MODE=production").replace(
            "P4_DB_NAME=phase4_ephemeral", "P4_DB_NAME=ragfinance",
        )
    env_file.write_text(example)
    values = config(env_file)
    assert values["P4_PUBLIC_ORIGIN"] == url
    proxy = (INFRA / "proxy" / f"{mode}.conf").read_text()
    for path in ("/", "/v1/", "realms/finance-staging/", "/healthz"):
        assert path in proxy
    assert "if (!-f /run/p4-proxy/live)" in proxy
    if mode == "ip_test":
        assert "listen 443" not in proxy and "ssl_certificate" not in proxy
        assert "allow @@ALLOW@@" in proxy and "deny all" in proxy
        assert "proxy_pass http://api:8080/v1/" in proxy
    else:
        assert "listen 443 ssl" in proxy and "Strict-Transport-Security" in proxy
        assert "proxy_pass http://api:3000/api/history/" in proxy
        assert "proxy_pass http://api:18443" not in proxy

    compose = INFRA / "docker-compose.phase4.yml"
    assert compose.read_text().count("condition: service_healthy") >= 8
    if shutil.which("docker") is not None and subprocess.run(
        ["docker", "compose", "version"], capture_output=True,
    ).returncode == 0:
        args = ["docker", "compose", "--env-file", str(env_file), "-f", str(compose)]
        if mode == "production":
            args += ["--profile", "production"]
        document = json.loads(subprocess.check_output([*args, "config", "--format", "json"],
                                                      env={**os.environ, **values}, text=True))
        assert {"postgres", "qdrant", "keycloak", "api", "web", "proxy"} <= document["services"].keys()
        assert ("worker" in document["services"]) == (mode == "production")
        assert document["networks"]["private"]["internal"]
        for name in ("postgres", "qdrant", "keycloak", "api", "web", "proxy"):
            service = document["services"][name]
            assert service["healthcheck"]["test"]
            assert ("ports" in service) == (name == "proxy")
        catalog = tmp_path / "catalog.env"
        catalog.write_text("PHASE4_LEARNING_VIDEO_FINANCIAL_INTRO=https://example.invalid/video\n"
                           "PHASE4_LEARNING_INSTRUCTOR_FINANCIAL=Staging Instructor\n")
        layer = ROOT / "src/phase4/release/api-catalog.compose.yml"
        configured = json.loads(subprocess.check_output(
            [*args, "-f", str(layer), "config", "--format", "json"],
            env={**os.environ, **values, "PHASE4_API_CATALOG_ENV_FILE": str(catalog)}, text=True,
        ))["services"]["api"]["environment"]
        assert configured["PHASE4_LEARNING_VIDEO_FINANCIAL_INTRO"] == "https://example.invalid/video"
        assert configured["PHASE4_LEARNING_INSTRUCTOR_FINANCIAL"] == "Staging Instructor"


def test_bootstrap_dry_run_orders_every_step_without_docker(tmp_path):
    env_file = tmp_path / "deployment.env"
    state_path = tmp_path / "brand-new-state"
    text = (INFRA / ".env.phase4.example").read_text().replace(
        "P4_STATE_DIR=/var/lib/ragfinance-p4-test", f"P4_STATE_DIR={state_path}",
    )
    env_file.write_text(text)
    result = subprocess.run([SCRIPTS / "bootstrap_server.sh", "--env-file", env_file,
                             "--dry-run", "--skip-docker-install"], cwd=tmp_path,
                            check=True, capture_output=True, text=True)
    lines = result.stdout.splitlines()
    assert [line[:5] for line in lines[:7]] == [f"[{i}/7]" for i in range(1, 8)]
    assert "018–041" in lines[4] and "ip_test" in lines[5]
    assert "http://192.0.2.10" in lines[7]
    assert not state_path.exists()
    unsafe = text.replace("IP_TEST_ALLOW_CIDR=127.0.0.1/32", "IP_TEST_ALLOW_CIDR=0.0.0.0/0")
    env_file.write_text(unsafe)
    assert subprocess.run([SCRIPTS / "bootstrap_server.sh", "--env-file", env_file, "--dry-run"],
                          capture_output=True).returncode != 0


def _seed_process(mode):
    return subprocess.run([sys.executable, "-m", "scripts.phase4.seed_ephemeral_test_data", "--emit-sql"],
                          cwd=ROOT, env={**os.environ, "DEPLOY_MODE": mode}, text=True, capture_output=True)


def test_seeding_is_explicitly_forbidden_in_production():
    rejected = _seed_process("production")
    assert rejected.returncode == 1
    assert not rejected.stdout


def test_seed_idempotence_and_hr_on_temporary_postgres(postgres):
    postgres.execute("""CREATE ROLE history_app;
         CREATE SCHEMA auth_l1;
         CREATE SCHEMA history_l1;
         CREATE TABLE auth_l1.owners(owner_id text PRIMARY KEY);
         CREATE TABLE history_l1.folders(owner_id text);
         CREATE TABLE history_l1.messages(owner_id text,conversation_id text,id text, UNIQUE(owner_id,conversation_id,id))""")
    run_migrations(postgres)
    emitted = _seed_process("ip_test")
    assert emitted.returncode == 0, emitted.stderr
    with pytest.raises((RuntimeError, psycopg.Error), match="EPHEMERAL_DATABASE_REQUIRED"):
        postgres.execute(emitted.stdout)
    postgres.execute("ROLLBACK")
    postgres.execute("CREATE TABLE coach_release.ephemeral_target (marker boolean)")
    for _ in range(2):
        postgres.execute(emitted.stdout)
    for table, count in (("auth_l1.owners", 8), ("coach_l1.financial_snapshots", 5),
                         ("coach_l1.assessment_attempts", 4), ("coach_l1.organizations", 3)):
        assert postgres.execute(f"SELECT count(*) FROM {table}").fetchone() == (count,)
    assert postgres.execute(
        "SELECT count(*) FROM coach_l1.assessment_attempts WHERE user_id='phase4-preview-member-1'"
    ).fetchone() == (0,)
    # An old seed row has a default updated_at distinct from its synthetic submitted_at.
    legacy = emitted.stdout.split("INSERT INTO coach_l1.assessment_attempts")[1].split(";")[0]
    legacy = "INSERT INTO coach_l1.assessment_attempts" + legacy.replace("phase4-preview-member-2", "phase4-preview-member-1")
    postgres.execute(legacy)
    postgres.execute(emitted.stdout)
    assert postgres.execute(
        "SELECT count(*) FROM coach_l1.assessment_attempts WHERE user_id='phase4-preview-member-1'"
    ).fetchone() == (0,)
    # A real zero-score submission has matching timestamps and must be preserved.
    submitted = legacy.replace("computed_result_json,submitted_at)", "computed_result_json,submitted_at,updated_at)")
    postgres.execute(submitted.replace("statement_timestamp()", "statement_timestamp(),statement_timestamp()"))
    postgres.execute(emitted.stdout)
    assert postgres.execute(
        "SELECT count(*) FROM coach_l1.assessment_attempts WHERE user_id='phase4-preview-member-1'"
    ).fetchone() == (1,)
    postgres.execute("SET ROLE history_app; SELECT set_config('app.owner_id','phase4-preview-hr',false)")
    allowed = postgres.execute("SELECT coach_l1.coach_hr_report(%s)", (ORG_HIGH,)).fetchone()[0]
    assert allowed["suppressed"] is False
    assert allowed["participation_rate"] == pytest.approx(71.4)
    forbidden = postgres.execute("SELECT coach_l1.coach_hr_report(%s)", (ORG_LOW,)).fetchone()[0]
    assert forbidden == {"suppressed": True, "min_required": 5}


def test_transfer_bundle_archives_tag_and_checksums_without_external_files(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    files = {
        **{name: "candidate fixture content\n" for name in REQUIRED_MEMBERS - {"RELEASE_SHA"}},
        "infra/phase4/docker-compose.phase4.yml": "services: {}\n",
        "infra/phase4/.env.phase4.example": "DEPLOY_MODE=ip_test\n",
        "scripts/phase4/bootstrap_server.sh": "#!/bin/bash\n",
        "tests/phase4/test_orchestrator_matrix.py": "# test source is delivered separately\n",
        "apps/web/private.env": "synthetic-only",
        "apps/web/.env.local": "synthetic-secret",
        "apps/api/.cline_worklog.md": "synthetic-secret",
        "apps/api/extra.py": "other release source",
        "infra/phase4/local.key": "synthetic-secret",
        "src/.aws/credentials": "synthetic-secret",
        ".tmp_domain_sources/ignored.json": "excluded",
        "docs/archive/excluded.md": "excluded",
    }
    for name, body in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)

    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()

    git("init", "--quiet")
    git("add", ".")
    tree = git("write-tree")
    commit = git("-c", "user.name=Release Test", "-c", "user.email=release@example.invalid",
                 "commit-tree", tree, "-m", "Temporary archive input")
    git("update-ref", "refs/tags/p4-slice9-test", commit)
    git("update-ref", "HEAD", commit)
    verify_test_checkout(repo, commit)
    (repo / "scripts/phase4/bootstrap_server.sh").write_text("uncommitted tree\n")
    with pytest.raises(AcceptanceError, match="clean tracked checkout"):
        verify_test_checkout(repo, commit)
    output = tmp_path / "release.tar.gz"
    subprocess.run([SCRIPTS / "build_transfer_bundle.sh", "--repo", repo,
                    "--ref", "p4-slice9-test", "--output", output], check=True)
    with tarfile.open(output) as archive:
        names = archive.getnames()
        assert REQUIRED_MEMBERS <= set(names)
        assert {"apps/api/standalone.py", "apps/api/schemas.py", "docs/phase4/openapi.json",
                "scripts/phase4/export_openapi.py", "scripts/phase4/sync_enrichment_index.py",
                "scripts/phase4/import_assessment_packs.py", "infra/phase4/keycloak-recovery-provider/Dockerfile",
                "docs/phase4/PHASE4_BACKEND_FINAL_HANDOFF_FA.md"} <= set(names)
        assert tuple(sorted(int(name.split('/')[-1][:3]) for name in names
                            if name.startswith('infra/postgres/migrations/'))) == tuple(range(18, 42))
        assert "tests/phase4/test_orchestrator_matrix.py" not in names
        assert not any(".cline_worklog" in name or name.endswith("local.key") or ".aws/" in name for name in names)
        assert not any(".tmp_domain_sources" in name or "docs/archive" in name or name.endswith("private.env") or ".env.local" in name for name in names)
        assert archive.extractfile("scripts/phase4/bootstrap_server.sh").read() == b"#!/bin/bash\n"
        assert archive.extractfile("RELEASE_SHA").read().decode().strip() == commit
        manifest = archive.extractfile("SHA256SUMS").read().decode().splitlines()
        assert len(manifest) == len(names) - 1
        for line in manifest:
            digest, name = line.split("  ", 1)
            assert sha256(archive.extractfile(name).read()).hexdigest() == digest
    assert verify_pack(output) == commit
    candidate = tmp_path / "candidate"
    candidate.mkdir()
    with tarfile.open(output) as archive:
        for name in archive.getnames():
            path = candidate / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(archive.extractfile(name).read())
    assert verify_pack(output, candidate) == commit
    extra = candidate / "apps/api/extra.py"
    extra.write_text("tampered optional source")
    with pytest.raises(PackError, match="Extracted release differs"):
        verify_pack(output, candidate)
    extra.write_text(files["apps/api/extra.py"])
    for member in ("src/phase4/profile/memory.py", "src/phase4/coaching/checkin.py",
                   "apps/api/routers/coaching.py", "apps/api/routers/chat_actions.py",
                   "src/phase4/orchestrator/chat_actions.py", "src/phase4/orchestrator/hybrid_cache.py",
                   "src/phase4/enrichment/live_retrieval.py"):
        (candidate / member).unlink()
        with pytest.raises(PackError, match="Extracted release file is missing"):
            verify_pack(output, candidate)
        (candidate / member).write_text(files[member])
    patch = candidate / "infra/postgres/migrations/041_phase4_coaching_roadmap_and_checkins.sql"
    patch.write_text("changed after packaging")
    with pytest.raises(PackError, match="Extracted release differs"):
        verify_pack(output, candidate)


def test_teardown_refuses_no_confirmation_and_production(tmp_path):
    sample = (INFRA / ".env.phase4.example").read_text()
    env_file = tmp_path / "deploy.env"
    env_file.write_text(sample.replace("DEPLOY_MODE=ip_test", "DEPLOY_MODE=production").replace(
        "P4_DB_NAME=phase4_ephemeral", "P4_DB_NAME=ragfinance",
    ))
    base = [SCRIPTS / "teardown_server.sh", "--env-file", env_file]
    assert b"--confirm-destroy" in subprocess.run(base, capture_output=True).stderr
    result = subprocess.run([*base, "--confirm-destroy"], capture_output=True)
    assert result.returncode != 0 and b"Production teardown is disabled" in result.stderr


def test_optional_integrations_are_validated_and_rendered_privately(tmp_path, monkeypatch):
    env_file = tmp_path / "deployment.env"
    state = tmp_path / "state"
    sample = (INFRA / ".env.phase4.example").read_text().replace(
        "P4_STATE_DIR=/var/lib/ragfinance-p4-test", f"P4_STATE_DIR={state}")
    settings = {
        "PHASE4_PAYMENT_MODE": "zarinpal_sandbox",
        "PHASE4_PAYMENT_MERCHANT_CODE": "synthetic-merchant",
        "PHASE4_PAYMENT_CALLBACK_URL": "https://ui.example.test/payment",
        "PHASE4_ENRICHMENT_QDRANT_URL": "http://qdrant:6333",
        "PHASE4_ENRICHMENT_COLLECTION": "phase4_enrichment_fixture",
        "PHASE4_ENRICHMENT_QDRANT_KEY": "synthetic-qdrant-key",
        "PHASE4_ENRICHMENT_READ_DSN": "host=postgres user=phase4_enrichment_reader password=synthetic-reader",
        "PHASE4_ENRICHMENT_LLM_URL": "https://model.example.test/v1/chat/completions",
        "PHASE4_ENRICHMENT_LLM_KEY": "synthetic-model-key-$#",
        "PHASE4_ENRICHMENT_LLM_MODEL": "fixture-model",
        "PHASE4_OIDC_ISSUER": "https://idp.example.test/realms/coach",
        "PHASE4_OIDC_AUDIENCE": "coach",
        "PHASE4_OIDC_JWKS_URL": "https://idp.example.test/realms/coach/protocol/openid-connect/certs",
        "PHASE4_CORS_ALLOWED_ORIGINS": "https://ui.example.test,http://localhost:3000",
        "PHASE4_CONSULTATION_AUDIO_DIR": "/var/lib/ragfinance/consultation-audio",
        "PHASE4_SMTP_HOST": "smtp.example.test", "PHASE4_SMTP_FROM": "coach@example.test",
        "PHASE4_SMTP_USERNAME": "synthetic-smtp-user", "PHASE4_SMTP_PASSWORD": "synthetic-smtp-$#",
    }
    text = "\n".join(f"{line.partition('=')[0]}={settings[line.partition('=')[0]]}"
                     if line.partition('=')[0] in settings else line for line in sample.splitlines()) + "\n"
    env_file.write_text(text)
    values = config(env_file)
    assert all(values[key] == value for key, value in settings.items())
    monkeypatch.setattr(os, "chown", lambda *args: None)
    prepare(values)
    private_file = state / "api-integrations.env"
    assert private_file.stat().st_mode & 0o777 == 0o600
    assert "PHASE4_ENRICHMENT_LLM_KEY=synthetic-model-key-$#" in private_file.read_text()
    assert "PHASE4_ENRICHMENT_READ_DSN=host=postgres user=phase4_enrichment_reader password=synthetic-reader" in private_file.read_text()
    assert "PHASE4_SMTP_PASSWORD" not in private_file.read_text()
    smtp = state / "smtp.json"
    assert smtp.stat().st_mode & 0o777 == 0o600
    assert json.loads(smtp.read_text())["smtpServer"]["password"] == settings["PHASE4_SMTP_PASSWORD"]
    assert "resetPasswordAllowed" not in json.loads(smtp.read_text())
    result = subprocess.run([sys.executable, "-m", "infra.phase4.deploy_config", "env", str(env_file)],
                            cwd=ROOT, capture_output=True, text=True, check=True)
    assert all(value not in result.stdout + result.stderr for key, value in settings.items()
               if key.endswith(("_KEY", "_PASSWORD", "_MERCHANT_CODE", "_USERNAME")))
    assert not any(key in result.stdout for key in settings)
    env_file.write_text(text.replace("phase4_enrichment_fixture", "shared_knowledge"))
    with pytest.raises(ValueError, match="optional integration"):
        config(env_file)


def test_openapi_export_bytes_match_live_contract():
    from apps.api.standalone import create_app
    expected = json.dumps(create_app().openapi(), ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    assert (ROOT / "docs/phase4/openapi.json").read_bytes() == expected.encode("utf-8")
