#!/usr/bin/env bash
set -euo pipefail
umask 077
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
repo="$root" ref= output=
while (($#)); do
    case "$1" in
        --repo) (($# >= 2)) || exit 2; repo=$2; shift ;;
        --ref) (($# >= 2)) || exit 2; ref=$2; shift ;;
        --output) (($# >= 2)) || exit 2; output=$2; shift ;;
        *) printf 'Unknown bundle option.\n' >&2; exit 2 ;;
    esac
    shift
done
if [[ -z "$ref" ]]; then
    ref="$(git -C "$repo" describe --exact-match --tags HEAD)" ||
        { printf 'Check out a reviewed release tag or pass --ref TAG.\n' >&2; exit 2; }
fi
commit="$(git -C "$repo" rev-parse --verify "refs/tags/$ref^{commit}")"
[[ -n "$output" ]] || output="./ragfinance-phase4-${commit:0:12}.tar.gz"
python3 - "$repo" "$commit" "$output" <<'PY'
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import os
import subprocess
import sys
import tarfile
from tempfile import NamedTemporaryFile

repo, commit, dest = sys.argv[1:]
dest = Path(dest)
allowed = (
    "AGENTS.md", "PROJECT_BRIEF.md", "apps", "src", "locks", "packages/contracts", "references/phase2",
    "infra/phase4", "infra/phase3_l1/Dockerfile.web", "infra/nb23-v4", "infra/postgres/migrations",
    "infra/arvan-staging/themes", "scripts/phase4", "docs/phase4/DEPLOYMENT_RUNBOOK_AVX2.md",
)
included = [path for path in allowed if subprocess.run(
    ["git", "-C", repo, "cat-file", "-e", f"{commit}:{path}"],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
).returncode == 0]
if not {"scripts/phase4", "infra/phase4"} <= set(included):
    sys.exit("The selected release tag does not contain the deployment scripts and Compose bundle.")
if dest.exists():
    sys.exit("The output already exists.")
with NamedTemporaryFile(dir=dest.parent, delete=False) as temp:
    temp_path = Path(temp.name)
try:
    hashes = {}
    with subprocess.Popen(["git", "-C", repo, "archive", "--format=tar", commit, "--", *included],
                          stdout=subprocess.PIPE) as source:
        with tarfile.open(fileobj=source.stdout, mode="r|") as archive, tarfile.open(temp_path, "w:gz") as result:
            for entry in archive:
                path = PurePosixPath(entry.name)
                if (not entry.isfile() or path.is_absolute() or ".." in path.parts
                    or any(part in {".tmp_domain_sources", "node_modules", ".next", ".git", "archive", "__pycache__"}
                           for part in path.parts)
                    or (path.name.startswith(".env") and path.name != ".env.phase4.example")
                    or path.suffix.lower() in {".pem", ".key", ".p12", ".pfx", ".env", ".sqlite", ".sqlite3", ".dump"}):
                    continue
                data = archive.extractfile(entry).read()
                hashes[entry.name] = sha256(data).hexdigest()
                result.addfile(entry, BytesIO(data))
            stamp = "RELEASE_SHA"
            data = (commit + "\n").encode()
            entry = tarfile.TarInfo(stamp)
            entry.size = len(data)
            result.addfile(entry, BytesIO(data))
            hashes[stamp] = sha256(data).hexdigest()
            data = "".join(f"{digest}  {name}\n" for name, digest in sorted(hashes.items())).encode()
            entry = tarfile.TarInfo("SHA256SUMS")
            entry.size = len(data)
            result.addfile(entry, BytesIO(data))
        if source.wait():
            sys.exit("git archive failed.")
    os.link(temp_path, dest)
    print(dest)
finally:
    temp_path.unlink(missing_ok=True)
PY
