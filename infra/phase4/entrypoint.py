"""Container entry points for the private product, isolated preview and release jobs."""

import json
import os
from pathlib import Path
import ssl
import sys
from urllib.error import HTTPError
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

from psycopg.conninfo import make_conninfo


def main():
    job = sys.argv[1] if len(sys.argv) > 1 else "api"
    mode = os.getenv("DEPLOY_MODE")
    if job == "oidc-health" or (job == "health" and mode == "production"):
        if job == "oidc-health":
            directory, port = Path("/run/p4-oidc"), 18444
        else:
            directory, port = Path("/run/p4-api"), 18443
        tls = ssl.create_default_context(cafile=str(directory / "health-ca.crt"))
        tls.load_cert_chain(directory / "health-client.crt", directory / "health-client.key")
        try:
            with build_opener(ProxyHandler({}), HTTPSHandler(context=tls)).open(
                f"https://127.0.0.1:{port}/", timeout=2
            ) as response:
                return 0 if response.status == 200 else 1
        except HTTPError as exc:
            with exc:
                return 0 if exc.code == 404 else 1
    if mode not in ("ip_test", "production"):
        return 2
    if job == "api":
        if mode == "production":
            command = ["-m", "apps.api.private_staging_asgi", "--config", "/run/p4-api/api-private.json"]
        else:
            command = ["-m", "uvicorn", "infra.phase4.preview:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
        os.execv(sys.executable, [sys.executable, *command])
    if job == "migrate":
        if mode == "ip_test":
            password = Path("/run/p4-migrate/postgres-password").read_text().strip()
            dsn = make_conninfo(host="postgres", user="postgres", dbname="phase4_ephemeral", password=password)
        else:
            dsn = Path("/run/p4-migrate/migration.dsn").read_text().strip()
        os.environ["PHASE4_MIGRATION_DSN"] = dsn
        from scripts.phase4.run_migrations import main as migrate
        return migrate()
    if job == "smoke":
        if mode == "ip_test":
            # The smoke container never needs the database password.
            os.environ["P4_DB_NAME"] = "phase4_ephemeral"
            from infra.phase4.preview import smoke_preview
            print(json.dumps(smoke_preview()))
            return 0
        data = json.loads(Path("/run/p4-smoke/environment.json").read_text())
        if not isinstance(data, dict) or set(data) - {
            "PHASE4_SMOKE_URL", "PHASE4_SMOKE_ISSUER", "PHASE4_SMOKE_AUDIENCE", "PHASE4_SMOKE_KID",
            "PHASE4_SMOKE_CA_FILE", "PHASE4_SMOKE_CLIENT_CERT_FILE", "PHASE4_SMOKE_CLIENT_KEY_FILE",
            "PHASE4_SMOKE_SIGNING_KEY_FILE", "PHASE4_SMOKE_IDENTITIES_FILE",
            "PHASE4_SMOKE_SUPPRESSED_ORG", "PHASE4_SMOKE_REPORT_ORG",
        } or data.get("PHASE4_SMOKE_URL") != "https://127.0.0.1:18443":
            return 2
        os.environ.update(data)
        from scripts.phase4.smoke_test import main as smoke
        return smoke()
    if job == "health":
        with build_opener(ProxyHandler({})).open("http://127.0.0.1:8080/healthz", timeout=2) as response:
            return 0 if response.status == 200 else 1
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        sys.exit("Phase 4 container startup, readiness, or smoke failed.")
