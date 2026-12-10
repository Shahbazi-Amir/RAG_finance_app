"""Check AVX2, deployment inputs and the domain bundle without exposing values."""

import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import platform
import re
import subprocess
from shutil import disk_usage
from urllib.parse import urlsplit

from src.phase4.domain.validator import load_configuration


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def check_avx2(system=None, cpuinfo=Path("/proc/cpuinfo"), runner=subprocess.run):
    system = system or platform.system()
    try:
        if system == "Linux":
            flags = [line.partition(":")[2].split() for line in cpuinfo.read_text(encoding="utf-8").splitlines()
                     if line.partition(":")[0].strip().lower() in {"flags", "features"}]
            if not flags:
                return Check("avx2", False, "Unknown: Linux CPU flags are unavailable.")
            supported = all("avx2" in values for values in flags)
        elif system == "Darwin":
            probe = runner(["/usr/sbin/sysctl", "-n", "hw.optional.avx2_0"],
                           capture_output=True, text=True, timeout=3, check=False)
            value = probe.stdout.strip()
            if probe.returncode or value not in {"0", "1"}:
                if platform.machine() == "arm64":
                    return Check("avx2", False, "Unsupported: native Apple Silicon does not expose AVX2.")
                return Check("avx2", False, "Unknown: macOS sysctl did not report AVX2.")
            supported = value == "1"
        else:
            return Check("avx2", False, f"Unknown: AVX2 probe is unavailable on {system}.")
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return Check("avx2", False, "Unknown: CPU feature probe could not be read.")
    return Check("avx2", supported, "Supported." if supported else "Unsupported by at least one reported CPU.")


def _https(value):
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and bool(url.hostname) and url.username is None
                and url.password is None and not url.query and not url.fragment
                and (url.port is None or 1 <= url.port <= 65535)
                and not any(char.isspace() for char in value))
    except ValueError:
        return False


def _gateway(environ):
    names = ("ARVAN_GATEWAY_URL", "ARVAN_GATEWAY_API_KEY")
    directory = environ.get("CREDENTIALS_DIRECTORY", "")
    if not directory:
        return tuple(environ.get(name, "").strip() for name in names)
    try:
        values = {}
        for line in (Path(directory) / "arvan-gateway").read_text(encoding="utf-8-sig").splitlines():
            match = re.fullmatch(r"\s*(?:export\s+)?(ARVAN_GATEWAY_URL|ARVAN_GATEWAY_API_KEY)\s*=\s*(.*)", line)
            if not match:
                continue
            name, value = match.groups()
            if name in values:
                return "", ""
            value = value.strip()
            if value.startswith(("'", '"')):
                if len(value) < 2 or value[-1] != value[0]:
                    return "", ""
                value = value[1:-1]
            else:
                value = value.split(" #", 1)[0].strip()
            values[name] = value
        return tuple(values.get(name, "") for name in names)
    except (OSError, UnicodeError):
        return "", ""


def _dsn_check(environ, name, role):
    from psycopg import Error
    from psycopg.conninfo import conninfo_to_dict

    try:
        value = environ.get(name, "").strip()
        options = conninfo_to_dict(value) if value else {}
        ok = bool(options.get("dbname") and options.get("user"))
        ok = ok and (options.get("user") == role if role else options.get("user") != "history_app")
    except (Error, ValueError):
        ok = False
    return Check(name, ok, "Configured." if ok else "Missing or invalid database name or role.")


def run_preflight(environ=None, *, avx2_check=check_avx2, domain_check=load_configuration):
    environ = os.environ if environ is None else environ
    url, key = _gateway(environ)
    key_ok = bool(key) and not any(char.isspace() for char in key) and "*" not in key and not key.startswith("<")
    checks = [
        avx2_check(),
        _dsn_check(environ, "PHASE4_MIGRATION_DSN", None),
        _dsn_check(environ, "DB_APP_DSN", "history_app"),
        _dsn_check(environ, "AUTH_REVOKER_DSN", "auth_revoker"),
        Check("ARVAN_GATEWAY_URL", _https(url), "HTTPS gateway configuration."),
        Check("ARVAN_GATEWAY_API_KEY", key_ok, "Gateway key presence and format."),
        Check("PHASE4_OIDC_ISSUER", _https(environ.get("PHASE4_OIDC_ISSUER", "")), "HTTPS OIDC issuer."),
    ]
    for name in ("PHASE4_OIDC_CLIENT_ID", "API_PRODUCT_PROOF_ISSUER", "API_PRODUCT_PROOF_AUDIENCE",
                 "API_PRODUCT_PROOF_KID"):
        passed = bool(re.fullmatch(r"[A-Za-z0-9._:/-]{1,256}", environ.get(name, "")))
        checks.append(Check(name, passed, "Authentication identifier configuration."))
    public_key = Path(environ.get("API_PRODUCT_PROOF_PUBLIC_KEY_PATH", ""))
    try:
        key_file = public_key.is_absolute() and public_key.is_file() and os.access(public_key, os.R_OK)
    except (OSError, ValueError):
        key_file = False
    checks.append(Check("API_PRODUCT_PROOF_PUBLIC_KEY_PATH", key_file, "Readable service proof public key file."))
    try:
        domain_check()
    except (OSError, ValueError):
        checks.append(Check("domain_configuration", False, "Active domain bundle did not validate."))
    else:
        checks.append(Check("domain_configuration", True, "Active domain bundle validated."))
    return checks


def bootstrap_preflight(mode, storage, *, avx2_check=check_avx2, meminfo=Path("/proc/meminfo")):
    """Host checks before Docker or the Python API environment is available."""
    cpu = avx2_check()
    if mode == "ip_test" and not cpu.passed:
        cpu = Check("avx2", True, cpu.detail + " Isolated preview does not load the frozen Worker.")
    try:
        memory_kib = int(next(line.split()[1] for line in meminfo.read_text().splitlines()
                              if line.startswith("MemTotal:")))
    except (OSError, ValueError, StopIteration, IndexError):
        memory_kib = 0
    ram_min = 8 if mode == "production" else 3
    disk_min = 30 if mode == "production" else 12
    path = Path(storage)
    while not path.exists():
        path = path.parent
    try:
        free = disk_usage(path).free
    except OSError:
        free = 0
    checks = [
        cpu,
        Check("ram", memory_kib >= ram_min * 1024**2, f"{memory_kib // 1024} MiB visible; need {ram_min} GiB."),
        Check("disk", free >= disk_min * 1024**3, f"{free // 1024**3} GiB free; need {disk_min} GiB."),
    ]
    try:
        load_configuration()
    except (OSError, ValueError):
        checks.append(Check("domain_configuration", False, "Active domain bundle did not validate."))
    else:
        checks.append(Check("domain_configuration", True, "Active domain bundle validated."))
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap", choices=("ip_test", "production"))
    parser.add_argument("--storage", default="/var/lib/docker")
    args = parser.parse_args()
    checks = bootstrap_preflight(args.bootstrap, args.storage) if args.bootstrap else run_preflight()
    ok = all(check.passed for check in checks)
    print(json.dumps({"ok": ok, "checks": [asdict(check) for check in checks]}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
