#!/usr/bin/env python3
"""Verify the offline Worker image and run its private socket service."""

import argparse
from importlib.metadata import distributions, version
import json
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import socket
import stat
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
import time

from prepare import C011_NAME, C011_SHA, ENGINE_SHA, PYTHON_VERSION, file_inventory, sha256

INSTALL = Path("/opt/nb23")
ASSETS = INSTALL / "assets"
WORK = Path("/work")
IPC = Path("/ipc/retrieval.sock")
CONTRACT_PACKAGES = ("qdrant-client", "onnxruntime", "transformers", "tokenizers")
IMPORTS = ("numpy", "onnxruntime", "huggingface_hub", "qdrant_client",
           "torch", "sentence_transformers", "transformers", "tokenizers")


def read_json(path):
    return json.loads(path.read_text())


def runtime_identity():
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise ValueError("the Worker requires linux/amd64")
    if platform.python_version() != PYTHON_VERSION:
        raise ValueError(f"the Worker requires CPython {PYTHON_VERSION}")
    return {
        "platform": "linux/amd64",
        "python": platform.python_version(),
        "soabi": sysconfig.get_config_var("SOABI"),
        "libc": os.confstr("CS_GNU_LIBC_VERSION"),
        "distributions": sorted([item.metadata["Name"], item.version] for item in distributions()),
    }


def record_runtime(base):
    if not re.fullmatch(r"[^\s]+@sha256:[a-f0-9]{64}", base):
        raise ValueError("BASE_IMAGE must reference an approved digest")
    manifest = read_json(ASSETS / "manifest.json")
    verify_contract_versions(manifest)
    identity = runtime_identity()
    # Keep JSON representation stable for a later exact comparison.
    (INSTALL / "runtime.json").write_text(json.dumps({
        "identity": identity, "base": base,
        "lock_sha256": sha256(Path("/runtime/requirements.lock")),
        "assets_manifest_sha256": sha256(ASSETS / "manifest.json"),
        "code": {name: sha256(INSTALL / name)
                 for name in ("engine.py", "worker.py", "worker_startup_state.py", "preflight.py", "prepare.py")},
    }, indent=2, sort_keys=True) + "\n")


def verify_contract_versions(manifest):
    for package in CONTRACT_PACKAGES:
        if version(package) != manifest["runtime_versions"][package]:
            raise ValueError(f"dependency version does not match C011: {package}")


def verify_assets():
    manifest = read_json(ASSETS / "manifest.json")
    if (manifest["format"], manifest["platform"], manifest["python"],
        manifest["engine_sha256"], manifest["c011_sha256"]) != (
            1, "linux/amd64", PYTHON_VERSION, ENGINE_SHA, C011_SHA):
        raise ValueError("unsupported asset manifest or engine contract")
    actual = file_inventory(ASSETS, ignore_manifest=True)
    expected = manifest["files"]
    if actual != expected:
        raise ValueError("asset inventory mismatch: "
                         f"missing={len(expected.keys() - actual.keys())}, "
                         f"extra={len(actual.keys() - expected.keys())}, "
                         f"changed={sum(actual[k] != expected[k] for k in actual.keys() & expected.keys())}")
    c011 = ASSETS / "artifacts" / C011_NAME
    if actual.get(f"artifacts/{C011_NAME}") != C011_SHA:
        raise ValueError("C011 checksum mismatch")
    if read_json(c011)["execution_contract"]["runtime_versions"] != manifest["runtime_versions"]:
        raise ValueError("manifest dependency versions differ from C011")
    verify_contract_versions(manifest)


def verify_environment():
    if os.getuid() == 0 or os.geteuid() == 0:
        raise ValueError("Worker must run as non-root")
    flags = [line.partition(":")[2].split() for line in Path("/proc/cpuinfo").read_text().splitlines()
             if line.partition(":")[0].strip() == "flags"]
    if not flags or any("avx2" not in processor for processor in flags):
        raise ValueError("AVX2 is not visible on every reported CPU")
    mounts = {}
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ", 1)
        mounts[left.split()[4]] = right.split()[0]
    sizes = {}
    for path in (WORK, Path("/tmp")):
        if mounts.get(str(path)) != "tmpfs" or not os.access(path, os.W_OK | os.X_OK):
            raise ValueError(f"writable tmpfs required: {path}")
        sizes[str(path)] = shutil.disk_usage(path).total
    return sizes


def verify():
    sizes = verify_environment()
    runtime = read_json(INSTALL / "runtime.json")
    if runtime["identity"] != runtime_identity():
        raise ValueError("runtime ABI or installed distributions differ from the build")
    for name, digest in runtime["code"].items():
        if sha256(INSTALL / name) != digest:
            raise ValueError(f"runtime code checksum mismatch: {name}")
    if runtime["code"]["engine.py"] != ENGINE_SHA:
        raise ValueError("engine checksum differs from the Worker pin")
    if sha256(ASSETS / "manifest.json") != runtime["assets_manifest_sha256"]:
        raise ValueError("asset manifest differs from the image build")
    verify_assets()
    os.environ["HF_HOME"] = str(ASSETS / "hf")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    subprocess.run([sys.executable, "-B", "-c",
                    "from importlib import import_module; import sys\n"
                    "for name in sys.argv[1:]: import_module(name)", *IMPORTS], check=True)
    print(json.dumps({
        "event": "portable_preflight", "uid": os.geteuid(), "avx2": True,
        "python": runtime["identity"]["python"], "soabi": runtime["identity"]["soabi"],
        "libc": runtime["identity"]["libc"], "base": runtime["base"],
        "lock_sha256": runtime["lock_sha256"], "tmpfs_bytes": sizes,
        "assets_manifest_sha256": runtime["assets_manifest_sha256"],
        "import_peak_rss_kib": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
    }), flush=True)


def worker_command(endpoint):
    # A real directory keeps root.resolve().parent on /work for the engine's
    # Qdrant scratch allocation. The imported asset trees remain read-only.
    repo = WORK / "repo"
    repo.mkdir()
    for child in (ASSETS / "repo").iterdir():
        (repo / child.name).symlink_to(child)
    return [sys.executable, "-B", str(INSTALL / "worker.py"), str(INSTALL / "engine.py"),
            str(repo), str(ASSETS / "artifacts"), "--socket", str(endpoint)]


def socket_request(endpoint, request):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(1)
        client.connect(str(endpoint))
        client.sendall(json.dumps(request).encode() + b"\n")
        with client.makefile("rb") as stream:
            return json.loads(stream.readline(4096))


def smoke(timeout):
    started = time.monotonic()
    with TemporaryDirectory(prefix="smoke-", dir=WORK) as directory:
        endpoint = Path(directory) / "worker.sock"
        worker = subprocess.Popen(worker_command(endpoint), stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        try:
            while time.monotonic() - started < timeout:
                if worker.poll() is not None:
                    raise ValueError(f"Worker exited before readiness: {worker.returncode}")
                try:
                    ready = socket_request(endpoint, {"probe": True})
                except OSError:
                    time.sleep(0.25)
                    continue
                fingerprint = socket_request(endpoint, {"version": True}).get("fingerprint", "")
                if ready != {"ready": True} or not re.fullmatch(r"[a-f0-9]{64}", fingerprint):
                    raise ValueError("unexpected Worker readiness or version response")
                ready_seconds = round(time.monotonic() - started, 3)
                status = Path(f"/proc/{worker.pid}/status").read_text().splitlines()
                worker_peak = next(int(line.split()[1]) for line in status if line.startswith("VmHWM:"))
                break
            else:
                raise TimeoutError("Worker readiness deadline exceeded")
        finally:
            worker.terminate()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait()
    peak_file = Path("/sys/fs/cgroup/memory.peak")
    peak = peak_file.read_text().strip() if peak_file.is_file() else ""
    print(json.dumps({
        "event": "portable_worker_ready", "fingerprint": fingerprint,
        "ready_seconds": ready_seconds,
        "worker_peak_rss_kib": worker_peak,
        "cgroup_peak_bytes": int(peak) if peak.isdecimal() else None,
    }), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--serve", action="store_true")
    mode.add_argument("--record-runtime", metavar="BASE_DIGEST")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    try:
        if args.record_runtime:
            record_runtime(args.record_runtime)
            return
        verify()
        if args.smoke:
            smoke(args.timeout)
        if args.serve:
            mode = IPC.parent.stat()
            if mode.st_uid != os.geteuid() or stat.S_IMODE(mode.st_mode) != 0o700:
                raise ValueError("IPC directory must belong to the Worker UID and have mode 0700")
            command = worker_command(IPC)
            os.execv(command[0], command)
    except (OSError, ValueError, KeyError, ImportError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"preflight failed: {error}\n")


if __name__ == "__main__":
    main()
