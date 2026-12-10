"""Run with python -m scripts.phase4.run_migrations from the repository root."""

from dataclasses import asdict
import json
import os
import sys

import psycopg

from src.phase4.release.migrations import MigrationError, run_migrations


def main():
    dsn = os.getenv("PHASE4_MIGRATION_DSN", "").strip()
    if not dsn:
        print("PHASE4_MIGRATION_DSN is required.", file=sys.stderr)
        return 2
    try:
        with psycopg.connect(dsn, connect_timeout=5) as conn:
            result = run_migrations(conn)
    except MigrationError as exc:
        print(f"Migration verification failed: {exc}", file=sys.stderr)
        return 1
    except psycopg.Error as exc:
        print(f"PostgreSQL operation failed ({exc.sqlstate or 'connection/configuration'}).", file=sys.stderr)
        return 1
    except (OSError, ValueError):
        print("Release configuration or migration file is invalid.", file=sys.stderr)
        return 1
    print(json.dumps(asdict(result), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
