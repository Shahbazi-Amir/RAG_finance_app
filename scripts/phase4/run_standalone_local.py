"""Serve Standalone on 127.0.0.1 using an already migrated, disposable PostgreSQL database.

Set DB_APP_DSN (history_app) and AUTH_MAPPER_DSN (auth_mapper) privately,
with explicit host=127.0.0.1. Use --print-dev-token for a 30-minute member
Bearer token for the local test identity. Keep its terminal output private.
"""

import argparse
import os
from pathlib import Path
import secrets
import sys
from time import time


CORS_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,null"


def local_dsn(setting, role):
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    options = conninfo_to_dict(os.environ[setting])
    if (options.get("host") != "127.0.0.1" or options.get("hostaddr", "127.0.0.1") != "127.0.0.1"
            or options.get("service") or os.getenv("PGSERVICE") or options.get("user") != role
            or not options.get("dbname") or "," in options.get("port", "")):
        raise ValueError(f"{setting} must select one loopback database as {role}")
    return make_conninfo(**{**options, "hostaddr": "127.0.0.1", "connect_timeout": "3"})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--print-dev-token", action="store_true")
    args = parser.parse_args(argv)
    if os.getenv("DEPLOY_MODE", "").strip().lower() == "production":
        parser.error("DEPLOY_MODE=production is forbidden for the local launcher")
    if args.host != "127.0.0.1":
        parser.error("The local launcher only binds to 127.0.0.1")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    if __package__ in (None, ""):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

    import jwt
    import psycopg
    import uvicorn

    try:
        os.environ["DB_APP_DSN"] = local_dsn("DB_APP_DSN", "history_app")
        os.environ["AUTH_MAPPER_DSN"] = local_dsn("AUTH_MAPPER_DSN", "auth_mapper")
        os.environ["PHASE4_CORS_ALLOWED_ORIGINS"] = CORS_ORIGINS
        from apps.api.standalone import connection, create_app

        with connection("DB_APP_DSN", "history_app") as conn:
            conn.execute("""SELECT 1 FROM coach_l1.qualitative_profiles LIMIT 0""")
            conn.execute("""SELECT 1 FROM coach_l1.coaching_roadmap_items LIMIT 0""")
            conn.execute("""SELECT 1 FROM coach_l1.coaching_checkins LIMIT 0""")
        with connection("AUTH_MAPPER_DSN", "auth_mapper") as conn:
            ready = conn.execute("""SELECT has_function_privilege(
                'auth_l1.map_identity(text,text)', 'EXECUTE') AS ready""").fetchone()
            if not ready["ready"]:
                raise RuntimeError("Identity mapping unavailable")
    except (KeyError, ValueError, RuntimeError, psycopg.Error):
        parser.exit(1, "Local PostgreSQL is unavailable or not ready. Check both loopback DSNs, "
                       "database roles and migrations 001..041.\n")

    verifier = None
    if args.print_dev_token:
        key = secrets.token_bytes(32)
        issuer, audience = "http://127.0.0.1/phase4-local-dev", "phase4-local-ui"

        def verifier(token):
            return jwt.decode(token, key, algorithms=["HS256"], issuer=issuer, audience=audience,
                              options={"require": ["iss", "aud", "exp", "sub"]})

        token = jwt.encode({"iss": issuer, "aud": audience, "sub": "phase4-local-ui-member",
                            "exp": int(time()) + 1800, "roles": ["member"]}, key, algorithm="HS256")
        print(f"Authorization: Bearer {token}", flush=True)

    uvicorn.run(create_app(verifier=verifier), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
