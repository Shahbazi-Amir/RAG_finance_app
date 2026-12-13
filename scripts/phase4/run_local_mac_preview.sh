#!/bin/bash
# Isolated synthetic preview. No production services or credentials are loaded.
set -euo pipefail
SCRIPT="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$SCRIPT")/../.."
ROOT="$PWD"
PG_BIN="${P4_LOCAL_PG_BIN:-}"
if [[ -z "$PG_BIN" ]] && command -v initdb >/dev/null; then
  PG_BIN="$(dirname "$(command -v initdb)")"
fi
if [[ -z "$PG_BIN" ]]; then
  for candidate in /opt/homebrew/opt/postgresql@17/bin /usr/local/opt/postgresql@17/bin \
    /Applications/Postgres.app/Contents/Versions/latest/bin /Library/PostgreSQL/*/bin \
    /opt/homebrew/Cellar/postgresql*/*/bin /usr/local/Cellar/postgresql*/*/bin /tmp/*/bin; do
    if [[ -x "$candidate/initdb" && -x "$candidate/pg_ctl" ]]; then
      PG_BIN="$candidate"; break
    fi
  done
fi
if [[ ! -x "$PG_BIN/initdb" || ! -x "$PG_BIN/pg_ctl" ]]; then
  echo 'PostgreSQL binaries missing. Install: brew install postgresql@17' >&2; exit 1
fi
export PATH="$PG_BIN:$PATH"
PYTHON="${P4_LOCAL_PYTHON:-}"
if [[ -z "$PYTHON" ]]; then
  for candidate in "$ROOT/.venv/bin/python" /tmp/p4-local-python/bin/python python3; do
    if "$candidate" -c 'import pytest,uvicorn,psycopg,fastapi,httpx,jwt,cryptography,openpyxl,PIL,pypdf,multipart' 2>/dev/null; then
      PYTHON="$candidate"; break
    fi
  done
fi
[[ -n "$PYTHON" ]] || { echo 'Python dependencies missing; set P4_LOCAL_PYTHON to the prepared interpreter.' >&2; exit 1; }
command -v node >/dev/null && command -v npm >/dev/null
[[ -d apps/web/node_modules ]] || { echo 'Web dependencies missing: npm --prefix apps/web ci' >&2; exit 1; }
STATE="${P4_LOCAL_PREVIEW_STATE_DIR:-/tmp/p4_local_preview_pg}"
export P4_LOCAL_PREVIEW_PG_PORT="${P4_LOCAL_PREVIEW_PG_PORT:-55432}"
export P4_LOCAL_PREVIEW_API_PORT="${P4_LOCAL_PREVIEW_API_PORT:-8080}"
export P4_LOCAL_PREVIEW_WEB_PORT="${P4_LOCAL_PREVIEW_WEB_PORT:-3000}"
umask 077
# Refuse to adopt or delete an unknown database directory.
mkdir -p "$STATE"
if [[ "${1:-}" != --lock-held ]]; then
  exec "$PYTHON" - "$STATE" "$SCRIPT" <<'PYLOCK'
import errno
import fcntl
import os
from pathlib import Path
import sys

state, script = sys.argv[1:]
# Keep a stable inode across invocations so stale recovery is serialized.
with open(Path(state) / "launcher.guard", "a") as guard:
    try:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("Preview already running.")
    lock = Path(state) / "launcher.lock"
    if lock.exists():
        try:
            pid = int((lock / "pid").read_text())
            if pid <= 1:
                raise ValueError()
            os.kill(pid, 0)
        except OSError as exc:
            if exc.errno != errno.ESRCH:
                sys.exit("Preview lock owner cannot be verified.")
        except ValueError:
            sys.exit("Preview lock PID is invalid.")
        else:
            sys.exit("Preview already running.")
        (lock / "pid").unlink()
        lock.rmdir()
    lock.mkdir()
    (lock / "pid").write_text(str(os.getpid()))
    os.set_inheritable(guard.fileno(), True)
    os.execv("/bin/bash", ["bash", script, "--lock-held"])
PYLOCK
fi
[[ "$(cat "$STATE/launcher.lock/pid")" == "$$" ]] || exit 1
export PHASE4_PREVIEW_LLM_URL PHASE4_PREVIEW_LLM_KEY PHASE4_PREVIEW_LLM_MODEL PHASE4_PREVIEW_LLM_AUTH_SCHEME
API_PID= WEB_PID= PG_STARTED=0
cleanup() {
  trap - EXIT INT TERM
  for pid in "$WEB_PID" "$API_PID"; do
    if [[ -n "$pid" ]]; then
      kill -TERM -- "-$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
  if [[ "$PG_STARTED" == 1 ]]; then pg_ctl -D "$STATE/data" -m fast -w stop >/dev/null; fi
  rm -f "$STATE/launcher.lock/pid"
  rmdir "$STATE/launcher.lock"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
"$PYTHON" - <<'PY'
import os
import socket
ports = [int(os.environ["P4_LOCAL_PREVIEW_" + service + "_PORT"]) for service in ("PG", "API", "WEB")]
if len(set(ports)) != 3 or any(not 1024 <= port <= 65535 for port in ports):
    raise SystemExit("Preview requires three distinct unprivileged ports.")
for port in ports:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',port))
PY
export DEPLOY_MODE=ip_test P4_DB_NAME=phase4_ephemeral
export P4_PG_HOST=127.0.0.1 P4_PG_PORT="$P4_LOCAL_PREVIEW_PG_PORT"
export PGHOST=127.0.0.1 PGPORT="$P4_LOCAL_PREVIEW_PG_PORT" PGUSER="$(id -un)"
export P4_PUBLIC_ORIGIN="http://127.0.0.1:$P4_LOCAL_PREVIEW_WEB_PORT" P4_LOCAL_MAC_PREVIEW=1
export PHASE4_UPLOADS_DIR="$STATE/uploads" PHASE4_VISION_ENABLED=false
mkdir -p "$STATE/uploads" "$STATE/socket"
if [[ ! -f "$STATE/data/PG_VERSION" ]]; then
  initdb -D "$STATE/data" --no-locale -E UTF8 --auth-local=trust --auth-host=scram-sha-256 >"$STATE/initdb.log"
fi
PG_OPTIONS="$("$PYTHON" -c 'import shlex,sys; print(shlex.join(["-h","127.0.0.1","-p",sys.argv[1],"-k",sys.argv[2]]))'   "$P4_LOCAL_PREVIEW_PG_PORT" "$STATE/socket")"
pg_ctl -D "$STATE/data" -l "$STATE/postgres.log" -o "$PG_OPTIONS" -w start >/dev/null
PG_STARTED=1
# Admin operations use the private local socket; API always uses password authentication.
export PGHOST="$STATE/socket"
export P4_PG_PASSWORD="$("$PYTHON" -c 'import secrets; print(secrets.token_hex(24))')"
"$PYTHON" - <<'PY'
import os
from pathlib import Path
import psycopg
from psycopg import sql
from src.phase4.release.migrations import run_migrations
from scripts.phase4.seed_ephemeral_test_data import seed_sql
with psycopg.connect(dbname='postgres',autocommit=True) as conn:
    names = ('history_app history_dispatch_reporter history_dispatch_reconciler '
             'auth_mapper auth_sessions auth_revoker auth_reauth auth_trust_api '
             'auth_replay_cleaner auth_reset_issuer auth_reset_executor auth_reset_lookup '
             'auth_reset_idp_recorder auth_login_bootstrap auth_login_issuer '
             'auth_login_binder auth_login_reader auth_login_cleaner auth_login_claim_reader').split()
    for name in sorted(names):
        if not conn.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',(name,)).fetchone():
            conn.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(name)))
    conn.execute(sql.SQL('ALTER ROLE history_app LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}').format(sql.Literal(os.environ['P4_PG_PASSWORD'])))
    if not conn.execute("SELECT 1 FROM pg_database WHERE datname='phase4_ephemeral'").fetchone():
        conn.execute('CREATE DATABASE phase4_ephemeral')
with psycopg.connect(dbname='phase4_ephemeral') as conn:
    if not conn.execute("SELECT to_regclass('history_l1.conversations')").fetchone()[0]:
        # Atomic baseline: interrupted initialization is safely retryable.
        for path in sorted(Path('infra/postgres/migrations').glob('*.up.sql')):
            if int(path.name[:3]) <= 17:
                conn.execute(path.read_text())
    conn.execute('CREATE SCHEMA IF NOT EXISTS coach_release')
    conn.execute('CREATE TABLE IF NOT EXISTS coach_release.ephemeral_target (marker boolean NOT NULL CHECK(marker))')
    conn.execute('REVOKE ALL ON SCHEMA coach_release FROM PUBLIC, history_app')
with psycopg.connect(dbname='phase4_ephemeral') as conn:
    run_migrations(conn)
with psycopg.connect(dbname='phase4_ephemeral') as conn:
    conn.execute(seed_sql())
PY
# Start each service in its own session so Ctrl+C also reaps Next's child process.
start_group() {
  "$PYTHON" -c 'import os,sys; os.setsid(); os.execvp(sys.argv[1],sys.argv[1:])' "$@" &
  STARTED_PID=$!
}
start_group "$PYTHON" -c '
import os, shlex, stat, sys
filename, port = sys.argv[1:]
if not os.environ.get("PHASE4_PREVIEW_LLM_KEY"):
    try:
        with os.fdopen(os.open(filename, os.O_RDONLY | os.O_NOFOLLOW)) as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 8192:
                raise ValueError()
            values = {}
            allowed = {"PHASE4_PREVIEW_LLM_" + name for name in ("URL", "KEY", "MODEL", "AUTH_SCHEME")}
            for line in source:
                name, separator, raw = line.strip().partition("=")
                if name in allowed and separator:
                    items = shlex.split(raw)
                    if len(items) != 1 or name in values:
                        raise ValueError()
                    values[name] = items[0]
            if all(values.get("PHASE4_PREVIEW_LLM_" + name) for name in ("URL", "KEY", "MODEL")):
                os.environ.update(values)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        print("Local preview model configuration ignored: invalid format or permissions.", file=sys.stderr)
os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "infra.phase4.preview:app",
                         "--host", "127.0.0.1", "--port", port, "--no-access-log"])
' "$STATE/llm.env" "$P4_LOCAL_PREVIEW_API_PORT"
API_PID=$STARTED_PID
start_group "$ROOT/apps/web/node_modules/.bin/next" dev "$ROOT/apps/web" -H 127.0.0.1 -p "$P4_LOCAL_PREVIEW_WEB_PORT"
WEB_PID=$STARTED_PID
"$PYTHON" - <<'PY'
import os
import time,urllib.request
for url in ('http://127.0.0.1:' + os.environ['P4_LOCAL_PREVIEW_API_PORT'] + '/healthz',
            os.environ['P4_PUBLIC_ORIGIN'] + '/phase4-preview'):
    for attempt in range(60):
        try:
            with urllib.request.urlopen(url,timeout=2) as response:
                if response.status==200: break
        except OSError: pass
        time.sleep(1)
    else: raise SystemExit('Preview readiness failed: '+url)
PY
printf '\nMember:     %s/phase4-preview\nSpecialist: %s/phase4-preview/specialist\nAdmin:      %s/phase4-preview/admin\nHR:         %s/phase4-preview/hr\nCtrl+C stops web, API and PostgreSQL.\n' \
  "$P4_PUBLIC_ORIGIN" "$P4_PUBLIC_ORIGIN" "$P4_PUBLIC_ORIGIN" "$P4_PUBLIC_ORIGIN"
while kill -0 "$API_PID" 2>/dev/null && kill -0 "$WEB_PID" 2>/dev/null; do sleep 1; done
exit 1
