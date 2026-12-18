"""Verify the deployment-critical members of a Phase 4 transfer archive."""

from hashlib import file_digest
import re
import tarfile

from src.phase4.release.migrations import MIGRATIONS


REQUIRED_MEMBERS = frozenset({
    "RELEASE_SHA", "infra/phase4/.env.phase4.example", "infra/phase4/docker-compose.phase4.yml",
    "infra/phase4/deploy_config.py", "infra/phase4/keycloak_recovery.py",
    "scripts/phase4/bootstrap_server.sh", "scripts/phase4/run_migrations.py",
    "src/phase4/release/acceptance.py", "src/phase4/release/api-catalog.compose.yml",
    "src/phase4/release/deployment-contract.txt",
    "src/phase4/release/migrations.py", "src/phase4/release/onnx_cpu.py",
    "src/phase4/release/pack.py", "src/phase4/release/preflight.py",
    "src/phase4/orchestrator/retrieval_quality.py", "src/phase4/orchestrator/answer_policy.py",
    "src/phase4/assessments/personalization.py",
    *(f"infra/postgres/migrations/{name}" for name in MIGRATIONS),
})


class PackError(ValueError):
    pass


def verify_pack(path, tree=None):
    """Return the candidate SHA after hashing required members without extraction."""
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
            if any(not entries[name].isfile() for name in REQUIRED_MEMBERS | {"SHA256SUMS"}):
                raise PackError("Required release files must be regular files")
            if entries["SHA256SUMS"].size > 4 * 1024 * 1024 or entries["RELEASE_SHA"].size > 128:
                raise PackError("Oversized release metadata")
            with archive.extractfile(entries["SHA256SUMS"]) as manifest:
                digests = {}
                for line in manifest.read().decode().splitlines():
                    digest, separator, name = line.partition("  ")
                    if not separator or not re.fullmatch(r"[a-f0-9]{64}", digest) or name in digests:
                        raise PackError("Invalid checksum manifest")
                    digests[name] = digest
            for name in sorted(REQUIRED_MEMBERS):
                expected = digests.get(name)
                with archive.extractfile(entries[name]) as content:
                    if file_digest(content, "sha256").hexdigest() != expected:
                        raise PackError(f"Missing or mismatched checksum: {name}")
                if tree is not None:
                    with (tree / name).open("rb") as extracted:
                        if file_digest(extracted, "sha256").hexdigest() != expected:
                            raise PackError(f"Extracted release differs from archive: {name}")
            with archive.extractfile(entries["RELEASE_SHA"]) as content:
                candidate = content.read().decode("ascii").strip()
            if not re.fullmatch(r"[a-f0-9]{40}", candidate):
                raise PackError("Invalid release candidate SHA")
            return candidate
    except (OSError, EOFError, UnicodeError, tarfile.TarError):
        raise PackError("Unreadable release archive") from None
