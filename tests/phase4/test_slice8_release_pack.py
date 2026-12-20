from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from scripts.phase4.smoke_test import Identity, SignedClient, SmokeError, run_smoke
from src.phase4.domain.validator import load_configuration
from src.phase4.orchestrator.cards import build_presentation, message_finances
from src.phase4.release import acceptance
from src.phase4.release.migrations import MIGRATION_DIR, MIGRATIONS, MigrationError, run_migrations
from src.phase4.release.preflight import check_avx2, run_preflight


_BASELINE = """
CREATE ROLE history_app;
CREATE SCHEMA auth_l1;
CREATE SCHEMA history_l1;
CREATE TABLE auth_l1.owners(owner_id text PRIMARY KEY);
CREATE TABLE history_l1.folders(owner_id text);
CREATE TABLE history_l1.messages(owner_id text,conversation_id text,id text, UNIQUE(owner_id,conversation_id,id));
INSERT INTO auth_l1.owners VALUES ('owner-one');
"""


class _EmbeddedPostgres:
    """Adapt an existing PGlite installation to the runner's connection interface."""

    _NODE = """
import {pathToFileURL} from 'node:url';
import {createInterface} from 'node:readline';
const {PGlite} = await import(pathToFileURL(process.argv[1]).href);
const db = new PGlite();
for await (const line of createInterface({input:process.stdin})) {
  const {sql,params} = JSON.parse(line);
  try {
    const result = params.length ? await db.query(sql,params,{rowMode:'array'})
                                 : (await db.exec(sql,{rowMode:'array'})).at(-1);
    console.log(JSON.stringify({rows:result?.rows??[]}));
  } catch (error) {
    console.log(JSON.stringify({error:error.message,code:error.code}));
  }
}
await db.close();
"""

    def __init__(self, process):
        self.process = process

    def execute(self, query, params=()):
        # Match psycopg's placeholder API while executing SQL on actual PostgreSQL.
        for index in range(len(params)):
            query = query.replace("%s", "$" + str(index + 1), 1)
        self.process.stdin.write(json.dumps({"sql": query, "params": params}) + "\n")
        self.process.stdin.flush()
        document = json.loads(self.process.stdout.readline())
        if "error" in document:
            raise RuntimeError(f"{document['code']}: {document['error']}")
        rows = [tuple(row) for row in document["rows"]]
        return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: next(iter(rows), None))

    @contextmanager
    def transaction(self):
        self.execute("BEGIN")
        try:
            yield
        except BaseException:
            self.execute("ROLLBACK")
            raise
        else:
            self.execute("COMMIT")


@pytest.fixture
def postgres(tmp_path):
    initdb, pg_ctl = shutil.which("initdb"), shutil.which("pg_ctl")
    module = os.getenv("PHASE4_TEST_PGLITE_MODULE")
    if module:
        with subprocess.Popen(["node", "--input-type=module", "-e", _EmbeddedPostgres._NODE, module],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
            try:
                yield _EmbeddedPostgres(process)
            finally:
                process.stdin.close()
                process.wait(timeout=10)
        return
    if not initdb or not pg_ctl or os.geteuid() == 0:
        pytest.skip("Requires local initdb/pg_ctl or an existing PHASE4_TEST_PGLITE_MODULE")
    data = tmp_path / "pg"
    with TemporaryDirectory(prefix="p4-pg-", dir="/tmp") as sockets:
        subprocess.run([initdb, "-D", str(data), "-U", "postgres", "-A", "trust", "--no-locale", "-E", "UTF8"],
                       stdout=subprocess.DEVNULL, check=True, timeout=30)
        subprocess.run([pg_ctl, "-D", str(data), "-l", str(tmp_path / "postgres.log"),
                        "-o", f"-k {sockets} -h ''", "-w", "start"], check=True, timeout=30)
        try:
            with psycopg.connect(host=sockets, user="postgres", dbname="postgres", autocommit=True) as conn:
                yield conn
        finally:
            subprocess.run([pg_ctl, "-D", str(data), "-m", "fast", "-w", "stop"], check=True, timeout=30)


def test_integrated_migrations_are_idempotent_and_verify_real_postgres(postgres, tmp_path):
    postgres.execute(_BASELINE)
    release = run_migrations(postgres)
    assert tuple(int(name[:3]) for name in MIGRATIONS) == tuple(range(18, 42))
    assert release.applied == MIGRATIONS and release.question_count == 15
    assert release.assessment_version == "financial-capability-fa-1"
    postgres.execute(
        """SET ROLE history_app;
           SELECT set_config('app.owner_id', 'owner-one', false);
           INSERT INTO coach_l1.financial_snapshots
           (owner_id,monthly_income_toman,monthly_expenses_toman,monthly_installments_toman,
            emergency_fund_toman,currency_input_unit,formula_version,computed_metrics)
           VALUES ('owner-one', 20, 10, 4, 42, 'toman', '1', '{}');
           RESET ROLE"""
    )
    again = run_migrations(postgres)
    assert again.applied == () and again.already_applied == MIGRATIONS
    expected_tail = ("036_phase4_consultation_audio_and_assessment_hub.sql",
                     "037_phase4_plans_billing_and_support.sql",
                     "038_phase4_metering_and_payment_provider.sql",
                     "039_phase4_enrichment_index_sync.sql",
                     "040_phase4_qualitative_profile_memory.sql",
                     "041_phase4_coaching_roadmap_and_checkins.sql")
    assert tuple(name for name, in postgres.execute(
        "SELECT name FROM coach_release.migrations ORDER BY name DESC LIMIT 6"
    ).fetchall())[::-1] == expected_tail
    assert postgres.execute("SELECT COUNT(*) FROM coach_l1.financial_snapshots").fetchone() == (1,)
    for name in MIGRATIONS:
        shutil.copyfile(MIGRATION_DIR / name, tmp_path / name)
    changed = tmp_path / MIGRATIONS[-1]
    changed.write_text(changed.read_text().replace("COMMIT;", "-- altered published bytes\nCOMMIT;"))
    with pytest.raises(MigrationError, match="Checksum mismatch"):
        run_migrations(postgres, tmp_path)
    postgres.execute("ALTER TABLE coach_l1.action_tasks NO FORCE ROW LEVEL SECURITY")
    with pytest.raises(MigrationError, match="Invalid RLS policy on action_tasks"):
        run_migrations(postgres)


def test_release_rolls_back_earlier_steps_when_verification_fails(postgres, tmp_path):
    postgres.execute(_BASELINE)
    for name in MIGRATIONS:
        shutil.copyfile(MIGRATION_DIR / name, tmp_path / name)
    last = tmp_path / MIGRATIONS[-1]
    last.write_text(last.read_text().replace("COMMIT;", "UPDATE coach_l1.assessment_versions SET is_active=false;\nCOMMIT;"))
    # Disable FORCE only within the intentionally bad fixture so its DML actually changes the catalog.
    last.write_text(last.read_text().replace("UPDATE coach_l1.assessment_versions SET is_active=false;",
                                              "ALTER TABLE coach_l1.assessment_versions NO FORCE ROW LEVEL SECURITY;\n"
                                              "UPDATE coach_l1.assessment_versions SET is_active=false;\n"
                                              "ALTER TABLE coach_l1.assessment_versions FORCE ROW LEVEL SECURITY;"))
    with pytest.raises(MigrationError, match="published 15-question assessment"):
        run_migrations(postgres, tmp_path)
    assert postgres.execute("SELECT to_regclass('coach_l1.financial_snapshots')").fetchone() == (None,)
    assert postgres.execute("SELECT to_regclass('coach_release.migrations')").fetchone() == (None,)


def test_preflight_hardware_config_and_secrets(tmp_path):
    cpuinfo = tmp_path / "cpuinfo"
    public_key = tmp_path / "proof.pub"
    public_key.touch()
    environ = {
        "PHASE4_MIGRATION_DSN": "dbname=release user=migrator",
        "DB_APP_DSN": "dbname=release user=history_app",
        "AUTH_REVOKER_DSN": "dbname=release user=auth_revoker",
        "ARVAN_GATEWAY_URL": "https://gateway.invalid/v1", "ARVAN_GATEWAY_API_KEY": "test-key-not-for-output",
        "PHASE4_OIDC_ISSUER": "https://idp.invalid/realms/smoke", "PHASE4_OIDC_CLIENT_ID": "web",
        "API_PRODUCT_PROOF_ISSUER": "urn:smoke", "API_PRODUCT_PROOF_AUDIENCE": "urn:product",
        "API_PRODUCT_PROOF_KID": "smoke", "API_PRODUCT_PROOF_PUBLIC_KEY_PATH": str(public_key),
    }
    cpuinfo.write_text("flags : sse2 avx avx2\nflags : avx2 sse2\n")
    checks = run_preflight(environ, avx2_check=lambda: check_avx2("Linux", cpuinfo))
    assert all(check.passed for check in checks)
    assert "test-key-not-for-output" not in repr(checks)
    cpuinfo.write_text("flags : sse2 avx avx2\nflags : avx sse2\n")
    checks = run_preflight({**environ, "ARVAN_GATEWAY_URL": "http://gateway.invalid"},
                           avx2_check=lambda: check_avx2("Linux", cpuinfo))
    assert {check.name for check in checks if not check.passed} == {"avx2", "ARVAN_GATEWAY_URL"}
    assert "Unknown" in check_avx2("Linux", tmp_path / "absent").detail

    cpuinfo.write_text("flags : avx2\n")
    vision = {**environ, "PHASE4_VISION_ENABLED": "true", "PHASE4_VISION_MODEL": "staging-model",
              "PHASE4_VISION_API_URL": "https://vision.invalid", "PHASE4_VISION_API_KEY": "fixture-only"}
    checks = run_preflight(vision, avx2_check=lambda: check_avx2("Linux", cpuinfo))
    assert all(check.passed for check in checks) and "fixture-only" not in repr(checks)
    checks = run_preflight({**vision, "PHASE4_VISION_API_KEY": ""},
                           avx2_check=lambda: check_avx2("Linux", cpuinfo))
    assert {check.name for check in checks if not check.passed} == {"vision_configuration"}


@pytest.mark.parametrize("negative", [None, "skipped", "missing", "duplicate"])
def test_staging_acceptance_requires_same_candidate_and_all_cases(tmp_path, monkeypatch, negative):
    sha, target = "a" * 40, "https://staging.example.test"
    engine = tmp_path / "artifacts/nb23-v4-bundle/engine.py"
    engine.parent.mkdir(parents=True)
    engine.touch()
    monkeypatch.setattr(acceptance, "verify_pack", lambda path, tree: sha)
    monkeypatch.setattr(acceptance, "verify_test_checkout", lambda tree, candidate: None)
    evidence = tmp_path / "manual.json"
    manual = {"candidate": sha, "target": target,
              "smtp": {"keycloak_reset_delivered": True, "evidence_id": "smtp-1"},
              "tone": {"reviewer": "reviewer", "evidence_id": "review-1",
                       "clarity": True, "empathy": True, "source_fidelity": True}}
    evidence.write_text(json.dumps(manual))

    def run(command, **kwargs):
        assert "--junitxml" in command
        suite = ElementTree.Element("testsuite")
        if command[-1] == "tests/phase4":
            assert kwargs["env"]["PHASE4_P1_REAL_MODEL_TEST"] == "0"
            assert "PHASE4_TEST_PGLITE_MODULE" not in kwargs["env"]
            for name in acceptance._BACKEND_REQUIRED:
                ElementTree.SubElement(suite, "testcase", name=name)
            ElementTree.ElementTree(suite).write(command[command.index("--junitxml") + 1])
            return SimpleNamespace(returncode=0)
        assert command[-2:] == list(acceptance._TESTS)
        for test, count in acceptance._CASES.items():
            for index in range(count):
                ElementTree.SubElement(suite, "testcase", name=f"{test}[{index}]")
        if negative == "skipped":
            ElementTree.SubElement(suite[0], "skipped")
        elif negative == "missing":
            suite.remove(suite[0])
        elif negative == "duplicate":
            suite[1].set("name", suite[0].get("name"))
        ElementTree.ElementTree(suite).write(command[command.index("--junitxml") + 1])
        return SimpleNamespace(returncode=0)

    if negative:
        with pytest.raises(acceptance.AcceptanceError):
            acceptance.run_acceptance("pack", target, evidence, tmp_path, tmp_path, runner=run)
    else:
        assert acceptance.run_acceptance("pack", target, evidence, tmp_path, tmp_path, runner=run)["automated_tests"] == 50
        with pytest.raises(acceptance.AcceptanceError, match="same candidate"):
            acceptance.validate_evidence(manual, "b" * 40, target)
        with pytest.raises(acceptance.AcceptanceError, match="email delivery"):
            acceptance.validate_evidence({**manual, "smtp": {}}, sha, target)
        with pytest.raises(acceptance.AcceptanceError, match="reviewer approval"):
            acceptance.validate_evidence({**manual, "tone": {}}, sha, target)
        with pytest.raises(acceptance.AcceptanceError, match="staging origin"):
            acceptance.run_acceptance("pack", "https://ragfinance.ir", evidence, tmp_path, tmp_path, runner=run)


@pytest.mark.parametrize(("reported", "expected"), [("1\n", True), ("0\n", False)])
def test_macos_sysctl_reports_avx2_without_raising(reported, expected):
    def execute(command, **kwargs):
        assert command == ["/usr/sbin/sysctl", "-n", "hw.optional.avx2_0"]
        assert kwargs["timeout"] == 3
        return SimpleNamespace(returncode=0, stdout=reported)

    assert check_avx2("Darwin", runner=execute).passed is expected


def test_signed_smoke_against_local_http_server():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    identities = {role: Identity(role, letter * 48, 0, 0)
                  for role, letter in (("admin", "A"), ("hr", "H"), ("member", "M"))}
    _, _, quiz = load_configuration()
    seen, audit = set(), []
    state = {"low_leak": False}
    coaching_reads = {
        "/v1/profile/memory": {"revision": 0, "goals_json": []},
        "/v1/coaching/roadmap": {key: [] for key in ("emergency", "medium_term", "long_term", "learning")},
        "/v1/coaching/checkin": {"progress_delta": {}, "missing_signals": []},
        "/v1/qa-bank": {"items": [{"credit_role": "direct_author"}]},
        "/v1/billing/plans": [{"code": "free", "question_limit": 10, "token_limit": 1000}],
    }
    overview = dict.fromkeys(("users", "profiles", "submitted_assessments", "action_completion_rate"), 1)
    overview["knowledge_sources"] = {}
    ready = build_presentation(figures=message_finances(
        "درآمد ۲۰ میلیون تومان، هزینه ۱۰ میلیون تومان، قسط ۴ میلیون تومان، صندوق اضطراری ۴۲ میلیون تومان"))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            self.serve()

        do_POST = do_GET
        do_PUT = do_GET

        def serve(self):
            target = urlsplit(self.path)
            method, path = self.command, target.path
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            assert self.headers["Authorization"].startswith("BFF-Assertion ")
            token = self.headers["Authorization"].split()[1]
            claims = jwt.decode(token, key.public_key(), algorithms=["RS256"], issuer="urn:smoke",
                                audience="urn:product")
            assert claims["jti"] not in seen and claims["method"] == method
            seen.add(claims["jti"])
            assert claims["raw_path_sha256"] == sha256(path.encode()).hexdigest()
            assert claims["raw_query_sha256"] == sha256(target.query.encode()).hexdigest()
            assert claims["body_sha256"] == sha256(body).hexdigest() and claims["body_len"] == len(body)
            role = claims["owner_id"]
            assert claims["session_ref"] == identities[role].session_ref
            audit.append((role, method, path))
            code, result = 200, {}
            if path == "/v1/admin/overview":
                code, result = (200, overview) if role == "admin" else (403, {"error": "FORBIDDEN"})
            elif path == "/v1/hr/report":
                if role != "hr":
                    code, result = 403, {"error": "FORBIDDEN"}
                elif parse_qs(target.query)["org"] == ["low"]:
                    result = {"suppressed": True, "min_required": 5}
                    if state["low_leak"]:
                        result["average_score"] = 42
                else:
                    result = {"suppressed": False, "participation_rate": 60, "average_score": 72,
                              "distribution": {"green": 40, "yellow": 40, "red": 20}, "priorities": ["debt"]}
            elif path == "/v1/profile":
                if method == "POST":
                    assert json.loads(body)["monthly_income"] == 20_000_000
                    code = 201
                result = {"snapshot": {"computed_metrics": {"dti": .2}}}
            elif path == "/v1/assessments/active":
                result = {"assessment": {**quiz, "submitted_result": state.get("score")}}
            elif path == "/v1/assessments/draft":
                data = json.loads(body) if body else {}
                result = {"draft": {"revision": 1, "answers_json": data["answers"]} if data else None}
            elif path == "/v1/assessments/submit":
                assert json.loads(body)["revision"] == 1
                state["score"] = {"score": 100, "dimension_scores": dict.fromkeys("abcde", 100)}
                result = {"attempt": {"status": "submitted", "computed_result_json": state["score"]}}
            elif path == "/v1/actions":
                code = 201 if method == "POST" else 200
                result = {"items": [{"title": f"اقدام {index}"} for index in range(3)]}
            elif path in coaching_reads:
                assert role == "member" and method == "GET"
                if path == "/v1/qa-bank":
                    assert parse_qs(target.query) == {"limit": ["1"]}
                result = coaching_reads[path]
            elif path == "/v1/coach/chat-actions/execute":
                assert role == "member" and method == "POST"
                data = json.loads(body)
                assert data["action_type"] == "record_checkin" and data["payload"] == {}
                assert data["action_id"].removeprefix("offer-") == data["idempotency_key"].removeprefix("cg3-")
                code, result = 404, {"detail": state.get("action_error", "CHAT_ACTION_NOT_FOUND")}
            elif path == "/v1/messages":
                assert json.loads(body)["kind"] == "send_message_request"
                code = 202
            elif path == "/v1/message-requests/live-result":
                assert set(parse_qs(target.query, keep_blank_values=True)) == {
                    "requested_conversation_id", "client_message_id", "idempotency_key",
                }
                if state.get("pending"):
                    result = {"kind": "arvan_staging_live_result", "contract_version": "staging.arvan_live_result.v1",
                              "state": "READY", "reply": ready.local_reply, "ui_cards": ready.ui_cards}
                else:
                    state["pending"] = True
                    result = {"state": "PENDING"}
            else:
                pytest.fail(f"unexpected smoke request: {path}")
            response = json.dumps(result, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(response)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = SignedClient(f"http://127.0.0.1:{server.server_port}", issuer="urn:smoke", audience="urn:product",
                                  kid="test", key=key, identities=identities, allow_loopback_http=True)
            result = run_smoke(client, "low", "high", timeout=5, poll_interval=0)
            assert result == {"ok": True, "assessment": "submitted", "hr_threshold": "both_cohorts_verified",
                              "chat_cards": 3}
            assert ("member", "POST", "/v1/assessments/submit") in audit
            assert run_smoke(client, "low", "high", timeout=5, poll_interval=0)["assessment"] == (
                "existing_submission_verified")
            assert all(("member", "GET", path) in audit for path in coaching_reads)
            assert ("member", "POST", "/v1/coach/chat-actions/execute") in audit
            state["action_error"] = "Not Found"
            with pytest.raises(SmokeError, match="unissued check-in offer"):
                run_smoke(client, "low", "high", timeout=5, poll_interval=0)
            state["low_leak"] = True
            with pytest.raises(SmokeError, match="suppress every metric"):
                run_smoke(client, "low", "high", timeout=5, poll_interval=0)
        finally:
            server.shutdown()
            thread.join(timeout=3)


@pytest.mark.parametrize("settings,expected", [
    ({"PHASE4_PAYMENT_MODE": "zarinpal_production"}, "payment_configuration"),
    ({"PHASE4_ENRICHMENT_COLLECTION": "other_collection"}, "enrichment_index_configuration"),
    ({"PHASE4_ENRICHMENT_LLM_KEY": "fixture-secret"}, "enrichment_model_configuration"),
    ({"PHASE4_OIDC_AUDIENCE": "coach"}, "standalone_oidc_configuration"),
    ({"PHASE4_CORS_ALLOWED_ORIGINS": "*"}, "cors_configuration"),
    ({"PHASE4_CONSULTATION_AUDIO_DIR": "relative"}, "consultation_audio_configuration"),
    ({"PHASE4_SMTP_PASSWORD": "fixture-secret"}, "smtp_configuration"),
])
def test_optional_preflight_rejects_partial_or_unsafe_configuration(settings, expected):
    from src.phase4.release.preflight import optional_integration_checks
    assert all(check.passed for check in optional_integration_checks({}))
    checks = optional_integration_checks(settings)
    assert {check.name for check in checks if not check.passed} == {expected}
    assert "fixture-secret" not in repr(checks)


def test_backend_acceptance_rejects_missing_or_skipped_required_cases(tmp_path):
    report = tmp_path / "backend.xml"
    suite = ElementTree.Element("testsuite")
    for name in acceptance._BACKEND_REQUIRED:
        ElementTree.SubElement(suite, "testcase", name=name)
    ElementTree.ElementTree(suite).write(report)
    assert acceptance.verify_backend_report(report) == len(acceptance._BACKEND_REQUIRED)
    ElementTree.SubElement(suite[0], "skipped")
    ElementTree.ElementTree(suite).write(report)
    with pytest.raises(acceptance.AcceptanceError, match="non-passing"):
        acceptance.verify_backend_report(report)
    suite.remove(suite[0])
    ElementTree.ElementTree(suite).write(report)
    with pytest.raises(acceptance.AcceptanceError, match="missing required"):
        acceptance.verify_backend_report(report)
