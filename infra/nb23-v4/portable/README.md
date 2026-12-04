# Portable NB23 retrieval Worker

The portable image contains Linux/amd64 CPython 3.11.18, the hash-locked Worker
dependencies and a prepared read-only asset tree. It runs offline as UID/GID
`10001:10001`. Use a native amd64 destination with AVX2 visible inside Docker.
The existing Arvan image and launcher are separate.

## Prepare and build

Use an approved offline input bundle. The repository input is an exported
asset tree with the original relative paths for the C011 chunks, sparse index
and Qdrant snapshot. Supply the C011 receipt directory and HF cache with the
two pinned model revisions under `hub/`. Keep snapshot file symlink targets
inside the supplied cache. Supply the approved engine lock and compatible
wheelhouse. Use a digest-pinned base with CPython 3.11.18 and the native shared
libraries required by that wheelhouse. Preload or otherwise provision that base
through the approved build environment.

Run from the root of `RAG_finance_app` with these inputs set to approved locations.
The context is disposable and ignored by Git.

```sh
portable=infra/nb23-v4/portable
mkdir -p "$portable/.build"
python3.11 -B "$portable/prepare.py" \
  --repo "$APPROVED_RETRIEVAL_EXPORT" --artifacts "$APPROVED_C011_DIR" \
  --hf "$APPROVED_HF_HOME" --engine artifacts/nb23-v4-bundle/engine.py \
  --lock "$APPROVED_ENGINE_LOCK" --lock-sha256 "$APPROVED_ENGINE_LOCK_SHA256" \
  --wheels "$APPROVED_ENGINE_WHEELHOUSE" --output "$portable/.build/context"
context="$portable/.build/context"
docker buildx build --check --platform linux/amd64 \
  --build-arg "BASE_IMAGE=$APPROVED_PYTHON_BASE" -f "$context/Dockerfile.portable" "$context"
docker buildx build --load --platform linux/amd64 --network none \
  --build-arg "BASE_IMAGE=$APPROVED_PYTHON_BASE" \
  -f "$context/Dockerfile.portable" -t nb23-worker:portable "$context"
```

`build-inputs.json` records SHA-256 for the staged inputs and `assets/manifest.json`
records file hashes and the dependency versions from C011. The build records the
actual SOABI, libc, installed distributions and lock digest in
`/opt/nb23/runtime.json`. Wheel and model staging dereferences approved in-tree
file symlinks. Provision model or asset changes as a new checked build.

## Transfer, verify and run

On the build host, export and record the image identity. Send the archive and
its expected checksum through the approved artifact channel.

```sh
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' nb23-worker:portable
mkdir -p "$portable/worker-export"
cd "$portable/worker-export"
docker save -o nb23-worker.tar nb23-worker:portable
sha256sum nb23-worker.tar > SHA256SUMS
```

On the AVX2 destination, verify before import. Size `/work` for the private
Qdrant copy and allow memory for tmpfs within the container memory budget. The
values below mirror the starting Worker limits and require destination testing.

```sh
sha256sum -c SHA256SUMS
docker load -i nb23-worker.tar
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' nb23-worker:portable
docker run --rm --pull=never --platform linux/amd64 --init --network none \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  --memory 6g --memory-swap 6g --cpus 4 --pids-limit 256 \
  --tmpfs /tmp:rw,nosuid,nodev,size=256m,mode=1777 \
  --tmpfs /work:rw,nosuid,nodev,size=2g,uid=10001,gid=10001,mode=0700 \
  nb23-worker:portable --smoke
```

`--check` verifies assets, CPU, ABI, tmpfs and imports without initializing
models. `--smoke` also initializes the Worker and verifies the private socket
readiness and version replies. Retain the JSON receipt with image ID,
startup time, RSS, tmpfs sizes and cgroup peak when available. Run with the same
restrictions and `--serve` for a persistent socket, adding a dedicated volume
at `/ipc`. Its root must be owned by UID 10001 with mode 0700, and the trusted
socket consumer must have the same UID. Optionally mount a verified volume at
`/opt/nb23/assets:ro`. It must contain the complete asset tree and match the
manifest hash recorded in the image.
