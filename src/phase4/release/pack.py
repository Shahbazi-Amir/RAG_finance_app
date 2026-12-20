"""Verify the deployment-critical members of a Phase 4 transfer archive."""

from hashlib import file_digest
import re
from pathlib import PurePosixPath
import tarfile

from src.phase4.release.migrations import MIGRATIONS


REQUIRED_MEMBERS = frozenset({
    "RELEASE_SHA", "infra/phase4/.env.phase4.example", "infra/phase4/docker-compose.phase4.yml",
    "infra/phase4/deploy_config.py", "infra/phase4/keycloak_recovery.py",
    "scripts/phase4/bootstrap_server.sh", "scripts/phase4/run_migrations.py",
    "scripts/phase4/build_transfer_bundle.sh", "scripts/phase4/smoke_test.py",
    "scripts/phase4/export_openapi.py", "scripts/phase4/sync_enrichment_index.py",
    "scripts/phase4/import_assessment_packs.py", "apps/api/standalone.py", "apps/api/schemas.py",
    "src/phase4/assessments/bulk_import.py",
    "docs/phase4/openapi.json", "docs/phase4/FRONTEND_API_CONTRACT_FA.md",
    "docs/phase4/ASSESSMENT_BULK_IMPORT_TEMPLATE.json", "docs/phase4/ASSESSMENT_BULK_IMPORT_TEMPLATE.csv",
    "docs/phase4/PHASE4_BACKEND_FINAL_HANDOFF_FA.md", "docs/phase4/DEPLOYMENT_RUNBOOK_AVX2.md",
    "infra/phase4/keycloak-recovery-provider/Dockerfile",
    "infra/phase4/keycloak-recovery-provider/src/finance/recovery/VerifiedEmailGate.java",
    "infra/phase4/keycloak-recovery-provider/src/finance/recovery/VerifiedEmailGateTest.java",
    "infra/phase4/keycloak-recovery-provider/resources/META-INF/services/org.keycloak.authentication.AuthenticatorFactory",
    "src/phase4/release/acceptance.py", "src/phase4/release/api-catalog.compose.yml",
    "src/phase4/release/deployment-contract.txt",
    "src/phase4/release/migrations.py", "src/phase4/release/onnx_cpu.py",
    "src/phase4/release/pack.py", "src/phase4/release/preflight.py",
    "src/phase4/orchestrator/retrieval_quality.py", "src/phase4/orchestrator/answer_policy.py",
    "src/phase4/assessments/personalization.py",
    "src/phase4/profile/memory.py",
    "src/phase4/orchestrator/qualitative.py", "src/phase4/orchestrator/chat_actions.py",
    "src/phase4/orchestrator/hybrid_cache.py",
    "src/phase4/coaching/roadmap.py", "src/phase4/coaching/positioning.py", "src/phase4/coaching/checkin.py",
    "src/phase4/enrichment/live_retrieval.py",
    "apps/api/routers/coaching.py", "apps/api/routers/chat_actions.py",
    *(f"infra/postgres/migrations/{name}" for name in MIGRATIONS),
})


def safe_member(name):
    path = PurePosixPath(name)
    excluded = {".tmp_domain_sources", "node_modules", ".next", ".git", "archive", "__pycache__",
                ".codex", ".agents", ".aws", ".ssh", ".venv", ".pytest_cache", ".cline_worklog.md",
                ".DS_Store", "id_rsa", "id_ed25519", "credentials.json", "secrets", "tmp", ".tmp"}
    return (not path.is_absolute() and ".." not in path.parts and not excluded.intersection(path.parts)
            and (not path.name.startswith(".env") or path.name == ".env.phase4.example")
            and path.suffix.lower() not in {".pem", ".key", ".p12", ".pfx", ".env", ".sqlite", ".sqlite3",
                                            ".dump", ".log", ".tmp", ".secret", ".swp", ".bak"})


class PackError(ValueError):
    pass


def verify_pack(path, tree=None):
    """Return the candidate SHA after hashing every manifest member without extraction."""
    try:
        with tarfile.open(path, "r:*") as archive:
            members = archive.getmembers()
            entries = {item.name.removeprefix("./"): item for item in members}
            if len(entries) != len(members):
                raise PackError("Duplicate archive member")
            missing = REQUIRED_MEMBERS | {"SHA256SUMS"}
            missing -= entries.keys()
            if missing:
                raise PackError("Missing release files: " + ", ".join(sorted(missing)))
            if any(not item.isfile() or not safe_member(name) for name, item in entries.items()):
                raise PackError("Release files must be safe regular files")
            if entries["SHA256SUMS"].size > 4 * 1024 * 1024 or entries["RELEASE_SHA"].size > 128:
                raise PackError("Oversized release metadata")
            with archive.extractfile(entries["SHA256SUMS"]) as manifest:
                digests = {}
                for line in manifest.read().decode().splitlines():
                    digest, separator, name = line.partition("  ")
                    if not separator or not re.fullmatch(r"[a-f0-9]{64}", digest) or name in digests:
                        raise PackError("Invalid checksum manifest")
                    digests[name] = digest
            if set(digests) != entries.keys() - {"SHA256SUMS"}:
                raise PackError("Checksum manifest must cover every release file")
            for name in sorted(digests):
                expected = digests.get(name)
                with archive.extractfile(entries[name]) as content:
                    if file_digest(content, "sha256").hexdigest() != expected:
                        raise PackError(f"Missing or mismatched checksum: {name}")
                if tree is not None:
                    file = tree / name
                    if file.resolve() != tree.resolve() / name or not file.is_file():
                        raise PackError(f"Extracted release file is missing or linked: {name}")
                    with file.open("rb") as extracted:
                        if file_digest(extracted, "sha256").hexdigest() != expected:
                            raise PackError(f"Extracted release differs from archive: {name}")
            with archive.extractfile(entries["RELEASE_SHA"]) as content:
                candidate = content.read().decode("ascii").strip()
            if not re.fullmatch(r"[a-f0-9]{40}", candidate):
                raise PackError("Invalid release candidate SHA")
            return candidate
    except (OSError, EOFError, UnicodeError, tarfile.TarError):
        raise PackError("Unreadable release archive") from None
