"""Validate deployment inputs and prepare isolated runtime mounts without sourcing shell code."""

import argparse
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import secrets
import sys
import tarfile

from src.phase4.release.preflight import (
    API_INTEGRATION_DEFAULTS, SMTP_DEFAULTS, _gateway, _https, optional_integration_checks,
)


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
_DEFAULTS = {
    "P4_POSTGRES_IMAGE": "postgres:17.11",
    "P4_QDRANT_IMAGE": "qdrant/qdrant:v1.14.1",
    "P4_KEYCLOAK_IMAGE": "quay.io/keycloak/keycloak:26.8.2",
    "P4_NGINX_IMAGE": "nginx:1.28-alpine",
    "P4_WORKER_IMAGE": "rag-nb23-worker:arvan-cp45",
    "P4_READY_TIMEOUT": "240",
    "P4_RUNTIME_DIR": "/etc/ragfinance-p4",
    "DOMAIN": "ragfinance.ir",
    "IP_TEST_ALLOW_CIDR": "127.0.0.1/32",
    "PHASE4_VISION_ENABLED": "false", "PHASE4_VISION_API_URL": "", "PHASE4_VISION_API_KEY": "",
    "PHASE4_VISION_MODEL": "", "PHASE4_UPLOADS_DIR": "/var/lib/ragfinance/uploads",
    **API_INTEGRATION_DEFAULTS, **SMTP_DEFAULTS,
}
_OPTIONAL_INTEGRATIONS = {*API_INTEGRATION_DEFAULTS, *SMTP_DEFAULTS}
_KEYS = {*_DEFAULTS, "DEPLOY_MODE", "SERVER_HOST", "P4_PROJECT", "P4_STATE_DIR", "P4_DB_NAME"}
_BACKUP_FILES = {"product.dump", "keycloak.dump", "roles.sql", "qdrant.tar", "sqlite.tar", "bundle.json"}
_MODE_MARKER = "deployment.json"


def config(path):
    values = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, separator, value = line.lstrip().partition("=")
        if key not in _OPTIONAL_INTEGRATIONS:
            value = value.strip()
        if (not separator or key not in _KEYS or key in values
                or any(ord(char) < 32 or ord(char) == 127 for char in value)):
            raise ValueError("Invalid or duplicate deployment setting.")
        if key not in _OPTIONAL_INTEGRATIONS and (
            not re.fullmatch(r"[A-Za-z0-9_.:/@+-]*", value)
            or not value and key not in {"PHASE4_VISION_API_URL", "PHASE4_VISION_API_KEY", "PHASE4_VISION_MODEL"}
        ):
            raise ValueError("Invalid deployment setting.")
        values[key] = value
    values = {**_DEFAULTS, **values}
    if not all(check.passed for check in optional_integration_checks(values)):
        raise ValueError("Invalid optional integration settings.")
    audio = values["PHASE4_CONSULTATION_AUDIO_DIR"]
    if audio and audio != "/var/lib/ragfinance/consultation-audio":
        raise ValueError("Compose audio storage must use the dedicated mount.")
    root = Path("/var/lib/ragfinance/uploads")
    uploads = Path(values["PHASE4_UPLOADS_DIR"])
    if (values["PHASE4_VISION_ENABLED"] not in ("true", "false") or
            ".." in uploads.parts or root not in (uploads, *uploads.parents)
            or values["PHASE4_VISION_API_URL"] and not _https(values["PHASE4_VISION_API_URL"])):
        raise ValueError("Invalid ingestion configuration.")
    mode = values["DEPLOY_MODE"]
    project, db = values["P4_PROJECT"], values["P4_DB_NAME"]
    if mode not in ("ip_test", "production") or not re.fullmatch(r"ragfinance-p4-[a-z0-9-]{1,40}", project):
        raise ValueError("Invalid deployment mode or project name.")
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", db) or db in {"postgres", "template0", "template1", "keycloak"}:
        raise ValueError("Invalid product database name.")
    if (mode == "ip_test") != (db == "phase4_ephemeral"):
        raise ValueError("Only ip_test may use phase4_ephemeral, and ip_test requires it.")
    if not 30 <= int(values["P4_READY_TIMEOUT"]) <= 900:
        raise ValueError("Invalid readiness timeout.")
    for name in ("P4_STATE_DIR", "P4_RUNTIME_DIR"):
        p = Path(values[name])
        if not p.is_absolute() or ".." in p.parts:
            raise ValueError("Runtime paths must be absolute and external to the checkout.")
        p = p.resolve()
        if len(p.parts) < 3 or ROOT in (p, *p.parents):
            raise ValueError("Runtime paths must be absolute and external to the checkout.")
        values[name] = str(p)
    state, runtime = (Path(values[name]) for name in ("P4_STATE_DIR", "P4_RUNTIME_DIR"))
    if state == runtime or state in runtime.parents or runtime in state.parents:
        raise ValueError("State and protected runtime paths must be separate.")
    if mode == "ip_test":
        host = str(ipaddress.IPv4Address(values["SERVER_HOST"]))
        cidr = ipaddress.IPv4Network(values["IP_TEST_ALLOW_CIDR"])
        if cidr.prefixlen < 24:
            raise ValueError("An operator CIDR of /24 or narrower is required for the HTTP preview.")
        allow = str(cidr)
    else:
        host = values["DOMAIN"]
        if not re.fullmatch(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host):
            raise ValueError("Production requires a DNS name.")
        allow = "127.0.0.1/32"
    production = mode == "production"
    values.update(
        P4_HOST=host,
        P4_ALLOW=allow,
        P4_PUBLIC_ORIGIN=("https://" if production else "http://") + host,
        P4_TLS_PORT_BIND="443:443" if production else "127.0.0.1:0:443",
        P4_APP_MODE="LIVE_DISPATCH" if production else "APP_ONLY",
        P4_AUTH_PROFILE="private-staging" if production else "preview",
        P4_PG_SSL="ssl=on" if production else "ssl=off",
        P4_KC_DB_URL="jdbc:postgresql://postgres:5432/keycloak"
        + ("?sslmode=verify-full&sslrootcert=/run/p4-db/db-ca.crt" if production else ""),
        P4_API_MOUNT=str(runtime / "api" if production else state / "api"),
        P4_WEB_MOUNT=str(runtime / "web" if production else state / "empty"),
        P4_PG_TLS_PATH=str(runtime / "postgres-tls" if production else state / "empty"),
        P4_PROXY_TLS_PATH=str(runtime / "public-tls" if production else state / "empty"),
        P4_MIGRATION_MOUNT=str(runtime / "migration" if production else state / "db-secrets"),
        P4_SMOKE_MOUNT=str(runtime / "smoke" if production else state / "empty"),
        P4_WORKER_REPO=str(runtime / "worker/repo" if production else state / "empty"),
        P4_WORKER_ARTIFACTS=str(runtime / "worker/artifacts" if production else state / "empty"),
    )
    return values


def fingerprint(values):
    return {name: values[name] for name in ("DEPLOY_MODE", "P4_PROJECT", "P4_DB_NAME", "P4_PUBLIC_ORIGIN")}


def _write(path, value, mode=0o600, owner=0):
    if path.is_symlink():
        raise ValueError("Unexpected symbolic link in deployment state.")
    tmp = path.with_name(path.name + "." + secrets.token_hex(4))
    try:
        tmp.write_text(value)
        tmp.chmod(mode)
        if owner:
            import os
            os.chown(tmp, owner, owner)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def check_production(values):
    runtime = Path(values["P4_RUNTIME_DIR"])
    paths = (
        "api/api-private.json", "api/engine.py", "api/arvan-gateway", "api/health-ca.crt",
        "api/health-client.crt", "api/health-client.key",
        "oidc/bootstrap-private.json", "oidc/health-ca.crt", "oidc/health-client.crt", "oidc/health-client.key",
        "web/web-private.json", "web/proxy-proof", "public-tls/fullchain.pem", "public-tls/privkey.pem",
        "postgres-tls/server.crt", "postgres-tls/server.key", "postgres-tls/ca.crt",
        "migration/migration.dsn", "smoke/environment.json",
        "database/postgres-password", "database/keycloak-password",
    )
    for name in paths:
        if not (runtime / name).is_file():
            raise ValueError(f"Missing production runtime input: {name}")
    for name in ("repo", "artifacts", "hf", ".venv-onnx-probe", ".python"):
        if not (runtime / "worker" / name).is_dir():
            raise ValueError(f"Missing frozen worker input: {name}")
    gateway_url, gateway_key = _gateway({"CREDENTIALS_DIRECTORY": str(runtime / "api")})
    if not _https(gateway_url) or not gateway_key or any(char.isspace() for char in gateway_key) or "*" in gateway_key:
        raise ValueError("Invalid Arvan gateway credential configuration.")
    api = json.loads((runtime / "api/api-private.json").read_text())
    web = json.loads((runtime / "web/web-private.json").read_text())
    oidc = json.loads((runtime / "oidc/bootstrap-private.json").read_text())
    if (api.get("listen_host"), api.get("listen_port"), api.get("execution_mode")) != (
        "127.0.0.1", 18443, "LIVE_DISPATCH",
    ) or (oidc.get("listen_host"), oidc.get("listen_port")) != ("127.0.0.1", 18444):
        raise ValueError("Private API and OIDC listeners must match the loopback contract.")
    if (web.get("public_origin") != values["P4_PUBLIC_ORIGIN"]
            or web.get("idp_authorization_origin") != values["P4_PUBLIC_ORIGIN"]
            or web.get("product_origin") != "https://127.0.0.1:18443"
            or web.get("bootstrap_origin") != "https://127.0.0.1:18444"
            or web.get("store_dir") != "/run/p4-web-state"
            or web.get("send_mode") != "LIVE_DISPATCH"
            or oidc.get("oidc_issuer") != values["P4_PUBLIC_ORIGIN"] + "/realms/finance-staging"
            or oidc.get("oidc_redirect_uri") != values["P4_PUBLIC_ORIGIN"] + "/api/auth/callback"):
        raise ValueError("Web and OIDC profiles must match the selected deployment origin.")
    if web.get("proxy_proof_file") != "/run/p4-web/proxy-proof":
        raise ValueError("Web profile must reference the mounted proxy proof.")
    return (runtime / "web/proxy-proof").read_text().strip()


def prepare(values):
    state = Path(values["P4_STATE_DIR"])
    runtime = Path(values["P4_RUNTIME_DIR"])
    production = values["DEPLOY_MODE"] == "production"
    proof = check_production(values) if production else None
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker = state / _MODE_MARKER
    if marker.is_symlink():
        raise ValueError("Unexpected deployment state link.")
    if marker.exists():
        if json.loads(marker.read_text()) != fingerprint(values):
            raise ValueError("Deployment state belongs to another mode or project.")
    else:
        if any(state.iterdir()):
            raise ValueError("Unmarked deployment state is not empty.")
        _write(marker, json.dumps(fingerprint(values)) + "\n")
    state.chmod(0o700)

    import os
    for name, owner, mode in (
        ("db-secrets", 11001, 0o755), ("api", 11001, 0o700), ("idp-secrets", 1000, 0o700),
        ("ipc", 11001, 0o700), ("sqlite", 11001, 0o700), ("web", 11003, 0o700),
        ("proxy", 0, 0o755), ("empty", 0, 0o755), ("vision", 11001, 0o700),
        ("consultation-audio", 11001, 0o700),
    ):
        folder = state / name
        folder.mkdir(exist_ok=True)
        if folder.is_symlink():
            raise ValueError("Unexpected symbolic link in deployment state.")
        folder.chmod(mode)
        os.chown(folder, owner, owner)

    def password(name, destination, owner, mode=0o600):
        path = state / destination / name
        if not path.exists():
            value = (runtime / "database" / name).read_text().strip() if production else secrets.token_urlsafe(36)
            if not re.fullmatch(r"[A-Za-z0-9_.+-]{20,128}", value):
                raise ValueError(f"Invalid database secret format: {name}")
            _write(path, value + "\n", mode, owner)
        return path.read_text()

    # postgres needs the init password before the entrypoint switches users.
    password("postgres-password", "db-secrets", 0, 0o644)
    keycloak = password("keycloak-password", "idp-secrets", 1000)
    _write(state / "db-secrets/keycloak-password", keycloak, 0o600)
    if not production:
        password("history-password", "api", 11001)
    else:
        _write(state / "idp-secrets/db-ca.crt", (runtime / "postgres-tls/ca.crt").read_text(), 0o644, 1000)
    _write(state / "vision/api-key", values["PHASE4_VISION_API_KEY"] + "\n", 0o600, 11001)
    # Compose reads this raw private file, rather than printing credentials in
    # the shell configuration output or interpolating them into the YAML.
    integration_env = "".join(f"{key}={values[key]}\n" for key in API_INTEGRATION_DEFAULTS if values[key])
    _write(state / "api-integrations.env", integration_env)
    if values["PHASE4_SMTP_HOST"]:
        from infra.phase4.keycloak_recovery import realm_settings
        smtp = realm_settings({key: values[key] for key in SMTP_DEFAULTS if values[key]})
        _write(state / "smtp.json", json.dumps(smtp, ensure_ascii=False) + "\n")
    else:
        (state / "smtp.json").unlink(missing_ok=True)
    (state / "proxy/live").unlink(missing_ok=True)
    template = (HERE / "proxy" / (values["DEPLOY_MODE"] + ".conf")).read_text()
    _write(state / "proxy/default.conf", template.replace("@@HOST@@", values["P4_HOST"])
           .replace("@@ALLOW@@", values["P4_ALLOW"]), 0o644)
    if production:
        if not re.fullmatch(r"[A-Za-z0-9_.+/=-]{32,256}", proof):
            raise ValueError("Invalid private proxy proof.")
        headers = f"""proxy_set_header Host {values['P4_HOST']};
proxy_set_header X-Forwarded-Host {values['P4_HOST']};
proxy_set_header X-Forwarded-Proto https;
proxy_set_header X-Forwarded-Port 443;
proxy_set_header X-Forwarded-For $remote_addr;
proxy_set_header Forwarded "";
proxy_set_header X-Forwarded-Client-Cert "";
proxy_set_header X-Auth-CI-Proxy-Proof "";
proxy_set_header X-Auth-Staging-Proxy-Proof "{proof}";
proxy_read_timeout 240s;
"""
        _write(state / "proxy/web.inc", headers, 0o600)


def backup_check(path, mode):
    manifest = path / "SHA256SUMS"
    if not manifest.is_file() or manifest.is_symlink():
        raise ValueError("Backup checksum file is missing.")
    entries = {}
    for line in manifest.read_text().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64}) [ *]([A-Za-z0-9._/-]+)", line)
        if not match or match[2] in entries:
            raise ValueError("Invalid backup checksum entry.")
        name = match[2]
        if name not in _BACKUP_FILES and not re.fullmatch(r"images/[a-zA-Z0-9._-]+\.tar", name):
            raise ValueError("Unexpected backup file.")
        file = path / name
        if not file.is_file() or file.resolve() != file:
            raise ValueError("Missing or linked backup file.")
        with file.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        if checksum != match[1]:
            raise ValueError("Backup checksum mismatch.")
        entries[name] = checksum
    if not _BACKUP_FILES <= entries.keys() or json.loads((path / "bundle.json").read_text()).get("mode") != mode:
        raise ValueError("Backup inputs are incomplete or belong to another mode.")
    if any(str(file.relative_to(path)) not in entries for file in (path / "images").glob("*.tar")):
        raise ValueError("An image archive is missing from the backup manifest.")
    for name in ("qdrant.tar", "sqlite.tar"):
        with tarfile.open(path / name, "r:*") as archive:
            for item in archive:
                entry = Path(item.name)
                if entry.is_absolute() or ".." in entry.parts or not (item.isdir() or item.isfile()):
                    raise ValueError("Unsafe member in backup volume archive.")
    return hashlib.sha256(manifest.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("env", "inputs", "prepare", "backup", "destroy"))
    parser.add_argument("env_file", type=Path)
    parser.add_argument("backup_dir", type=Path, nargs="?")
    args = parser.parse_args()
    try:
        values = config(args.env_file)
        if args.command == "env":
            for key, value in values.items():
                if key != "PHASE4_VISION_API_KEY" and key not in _OPTIONAL_INTEGRATIONS:
                    print(key + "=" + value)
        elif args.command == "prepare":
            prepare(values)
        elif args.command == "inputs" and values["DEPLOY_MODE"] == "production":
            check_production(values)
        elif args.command == "backup":
            print(backup_check(args.backup_dir.resolve(strict=True), values["DEPLOY_MODE"]))
        elif args.command == "destroy":
            state = Path(values["P4_STATE_DIR"])
            if values["DEPLOY_MODE"] != "ip_test" or json.loads(
                (state / _MODE_MARKER).read_text(),
            ) != fingerprint(values):
                raise ValueError("Destroy allowed only for a matching marked ip_test deployment.")
    except (OSError, KeyError, ValueError, TypeError, tarfile.TarError):
        print("Invalid deployment input, protected runtime configuration, or backup.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
