"""Plan or run acceptance for an extracted Phase 4 staging release.

Run only on an approved staging candidate. The model tests use their existing
environment opt-in and provider settings. SMTP and Persian tone are observed
by operators and recorded as evidence, never sent or graded by this script.
See deployment-contract.txt for the checklist and evidence format.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from xml.etree import ElementTree

from src.phase4.release.pack import PackError, verify_pack


_TESTS = (
    "tests/phase4/test_orchestrator_matrix.py",
    "tests/phase3/api/test_arvan_live_dispatch.py",
)
_CASES = {
    "test_p1_real_model_semantic_matrix": 48,
    "test_overlay_applies_to_actual_pin_when_bundle_is_available": 1,
    "test_pinned_gate_preserves_native_answer_without_legacy_claims_schema": 1,
}
_BACKEND_REQUIRED = frozenset({
    "test_integrated_migrations_are_idempotent_and_verify_real_postgres",
    "test_transfer_bundle_archives_tag_and_checksums_without_external_files",
    "test_both_message_routes_preserve_gate", "test_smtp_only_patch_uses_tls_and_never_toggles_recovery",
    "test_c_zarinpal", "test_reindex_publication_rollback_and_replay", "test_export_matches",
    "test_bearer_owner_isolation", "test_signed_bff_and_bearer_share_owner_boundary",
    "test_hundred_packs_and_collision",
})
_CHECKLIST = (
    "Verify the transfer archive and its extracted candidate.",
    "Prepare a clean test checkout at that same SHA; deployment archives omit the tests.",
    "Run the complete offline phase-4 backend regression on native PostgreSQL 17 (no skips).",
    "Configure the real-model opt-in/provider settings and mount the pinned engine.",
    "Request Keycloak recovery for a disposable verified staging account and verify receipt.",
    "Record SMTP delivery and reviewer approval of Persian clarity, empathy and source fidelity.",
    "Run the 50 targeted cases; no skipped, xfailed or failed tests are accepted.",
)


class AcceptanceError(ValueError):
    pass


def _reference(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 160


def _staging_target(value):
    try:
        parts = urlsplit(value)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                or parts.password is not None or parts.hostname.rstrip(".") in {"ragfinance.ir", "www.ragfinance.ir"}
                or parts.query or parts.fragment or parts.path not in ("", "/")
                or (parts.port is not None and not 1 <= parts.port <= 65535)
                or any(char.isspace() for char in value)):
            raise ValueError()
    except ValueError:
        raise AcceptanceError("An approved HTTPS staging origin is required") from None
    return value.rstrip("/")


def validate_evidence(evidence, candidate, target):
    if (not isinstance(evidence, dict) or evidence.get("candidate") != candidate
            or evidence.get("target") != target):
        raise AcceptanceError("Manual evidence must identify the same candidate SHA and staging origin")
    smtp, tone = evidence.get("smtp"), evidence.get("tone")
    if (not isinstance(smtp, dict) or smtp.get("keycloak_reset_delivered") is not True
            or not _reference(smtp.get("evidence_id"))):
        raise AcceptanceError("Recorded Keycloak recovery email delivery is required")
    if (not isinstance(tone, dict) or not _reference(tone.get("reviewer"))
            or not _reference(tone.get("evidence_id"))
            or any(tone.get(key) is not True for key in ("clarity", "empathy", "source_fidelity"))):
        raise AcceptanceError("Recorded reviewer approval of the Persian answer rubric is required")


def verify_pytest_report(path):
    try:
        document = ElementTree.parse(path)
    except (OSError, ElementTree.ParseError):
        raise AcceptanceError("Missing or unreadable acceptance pytest report") from None
    counts, ids = dict.fromkeys(_CASES, 0), set()
    for case in document.iter("testcase"):
        name = case.get("name", "")
        test = name.partition("[")[0]
        if (test not in counts or name in ids or any(
                case.find(status) is not None for status in ("failure", "error", "skipped"))):
            raise AcceptanceError("Acceptance report contains an unexpected, duplicate or non-passing case")
        ids.add(name)
        counts[test] += 1
    if counts != _CASES:
        raise AcceptanceError("Acceptance requires all 48 model cases and both pinned-asset cases")


def verify_backend_report(path):
    try:
        cases = list(ElementTree.parse(path).iter("testcase"))
    except (OSError, ElementTree.ParseError):
        raise AcceptanceError("Missing or unreadable backend pytest report") from None
    seen = set()
    names = set()
    for case in cases:
        name = case.get("name", "")
        ident = (case.get("classname", ""), name)
        if not name or ident in seen or any(case.find(status) is not None for status in ("failure", "error", "skipped")):
            raise AcceptanceError("Backend regression contains a duplicate or non-passing case")
        seen.add(ident)
        names.add(name.partition("[")[0])
    if not _BACKEND_REQUIRED <= names:
        raise AcceptanceError("Backend regression is missing required release cases")
    return len(cases)


def verify_test_checkout(tree, candidate):
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tree,
                                       text=True, stderr=subprocess.DEVNULL, timeout=10).strip()
        dirty = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"],
                                        cwd=tree, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        raise AcceptanceError("Cannot verify the test checkout revision") from None
    if head != candidate or dirty:
        raise AcceptanceError("Tests require a clean tracked checkout of the candidate SHA")


def run_acceptance(pack, target, evidence_path, tree, test_tree, *, runner=subprocess.run):
    target = _staging_target(target)
    candidate = verify_pack(pack, tree)
    try:
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise AcceptanceError("Unreadable manual acceptance evidence") from None
    validate_evidence(evidence, candidate, target)
    verify_test_checkout(test_tree, candidate)
    if not (test_tree / "artifacts/nb23-v4-bundle/engine.py").is_file():
        raise AcceptanceError("The pinned engine artifact must be mounted before acceptance")
    with TemporaryDirectory(prefix="p4-acceptance-") as directory:
        backend_report = Path(directory) / "backend.xml"
        report = Path(directory) / "pytest.xml"
        env = {key: value for key, value in os.environ.items() if key != "PYTEST_ADDOPTS"}
        local_env = {key: value for key, value in env.items() if key != "PHASE4_TEST_PGLITE_MODULE"}
        local_env["PHASE4_P1_REAL_MODEL_TEST"] = "0"
        backend_command = [sys.executable, "-m", "pytest", "-o", "addopts=", "-k",
                           "not test_p1_real_model_semantic_matrix", "--junitxml", str(backend_report), "tests/phase4"]
        try:
            backend = runner(backend_command, cwd=test_tree, env=local_env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, timeout=1200)
        except (OSError, subprocess.TimeoutExpired):
            raise AcceptanceError("Backend regression could not run within its time budget") from None
        backend_tests = verify_backend_report(backend_report)
        if backend.returncode:
            raise AcceptanceError("Backend regression did not finish successfully")
        command = [sys.executable, "-m", "pytest", "-o", "addopts=", "-k", " or ".join(_CASES),
                   "--junitxml", str(report), *_TESTS]
        try:
            completed = runner(command, cwd=test_tree, env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=1200)
        except (OSError, subprocess.TimeoutExpired):
            raise AcceptanceError("Acceptance pytest could not run within its time budget") from None
        verify_pytest_report(report)
        if completed.returncode:
            raise AcceptanceError("Acceptance pytest did not finish successfully")
    return {"ok": True, "candidate": candidate, "automated_tests": 50, "backend_tests": backend_tests,
            "smtp_delivery": "reviewed_evidence", "persian_tone": "reviewed_evidence"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="run the targeted tests after checking manual evidence")
    parser.add_argument("--pack", type=Path, help="transfer archive from the release builder")
    parser.add_argument("--target", help="approved staging HTTPS origin")
    parser.add_argument("--test-tree", type=Path, help="clean Git checkout of the candidate SHA for pytest")
    parser.add_argument("--manual-evidence", type=Path, help="recorded SMTP and tone review evidence")
    args = parser.parse_args()
    if not args.run:
        print(json.dumps({"checklist": _CHECKLIST, "automated_cases": _CASES}, indent=2))
        return 0
    if not all((args.pack, args.target, args.manual_evidence, args.test_tree)):
        parser.error("--run requires --pack, --target, --manual-evidence and --test-tree")
    try:
        result = run_acceptance(args.pack, args.target, args.manual_evidence, Path.cwd(), args.test_tree)
    except (AcceptanceError, PackError) as exc:
        print(f"Acceptance blocked: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
