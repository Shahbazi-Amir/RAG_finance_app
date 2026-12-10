#!/usr/bin/env bash
set -euo pipefail
umask 077
source "$(dirname -- "${BASH_SOURCE[0]}")/deploy_common.sh"

env_file= backup= dry=0 skip_install=0
while (($#)); do
    case "$1" in
        --env-file) (($# >= 2)) || fail "--env-file requires a path"; env_file=$2; shift ;;
        --backup-dir) (($# >= 2)) || fail "--backup-dir requires a path"; backup=$2; shift ;;
        --dry-run) dry=1 ;;
        --skip-docker-install) skip_install=1 ;;
        *) fail "Unknown bootstrap option." ;;
    esac
    shift
done
command -v python3 >/dev/null || fail "Python 3 is required for host preflight."
load_deployment "$env_file"
if [[ -n "$backup" ]] && ((!dry)); then backup="$(cd -- "$backup" && pwd -P)"; fi
cd "$root"

phase() { printf '[%s/7] %s\n' "$1" "$2"; }
phase 1 "Preflight: AVX2, RAM, disk, deployment configuration and active domain"
if ((dry)); then
    phase 2 "Check Docker and Compose"
    phase 3 "Load optional images and restore PostgreSQL, Keycloak, Qdrant and SQLite"
    phase 4 "Build and start Compose; wait for healthy services"
    phase 5 "Apply and verify migrations 018–022"
    phase 6 "Seed synthetic data only in ip_test (selected: $DEPLOY_MODE)"
    phase 7 "Run smoke tests and print the browser URL"
    printf 'Dry run only. Planned browser URL: %s\n' "$P4_PUBLIC_ORIGIN"
    exit 0
fi
[[ "$(uname -s)" == Linux ]] || fail "Actual bootstrap requires Linux."
[[ "$(id -u)" == 0 ]] || fail "Run actual bootstrap with host administrator privileges."
python3 -m src.phase4.release.preflight --bootstrap "$DEPLOY_MODE" --storage /var/lib/docker
python3 -m src.phase4.release.preflight --bootstrap "$DEPLOY_MODE" --storage "$P4_STATE_DIR" >/dev/null
python3 -m infra.phase4.deploy_config inputs "$env_file"

phase 2 "Check Docker and Compose"
if ! command -v docker >/dev/null || ! "${docker_cmd[@]}" compose version >/dev/null 2>&1; then
    ((skip_install == 0)) || fail "Docker and the Compose v2 plugin are required."
    # This file is OS metadata, not the user-provided deployment configuration.
    source /etc/os-release
    [[ "$ID" == ubuntu || "$ID" == debian ]] && [[ "$VERSION_CODENAME" =~ ^[a-z0-9]+$ ]] ||
        fail "Automatic Docker installation requires Ubuntu or Debian."
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates curl
    install -d -m 0755 /etc/apt/keyrings
    curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc
    chmod 0644 /etc/apt/keyrings/docker.asc
    printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/%s %s stable\n' \
        "$(dpkg --print-architecture)" "$ID" "$VERSION_CODENAME" > /etc/apt/sources.list.d/ragfinance-docker.list
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    systemctl enable --now docker
fi
"${docker_cmd[@]}" info >/dev/null 2>&1 || fail "Docker daemon is unavailable."
# Required for service_healthy + optional profile dependencies.
"${docker_cmd[@]}" compose version --short | python3 -c 'import re,sys; v=re.match(r"v?(\d+)\.(\d+)",sys.stdin.read());sys.exit(0 if v and tuple(map(int,v.groups())) >= (2,20) else 1)' ||
    fail "Docker Compose 2.20 or newer is required."

phase 3 "Prepare runtime and restore optional frozen backup"
install -d -m 0755 /run/lock
exec 8>"/run/lock/$P4_PROJECT.lock"
flock -n 8 || fail "Another operation is using this Compose project."
backup_id=
if [[ -n "$backup" ]]; then
    backup_id="$(python3 -m infra.phase4.deploy_config backup "$env_file" "$backup")"
fi
restore_state="$P4_STATE_DIR/restored"
[[ ! -e "$restore_state/pending" ]] || fail "An earlier restore stopped. Inspect the isolated destination before retrying."
python3 -m infra.phase4.deploy_config prepare "$env_file"
"${compose[@]}" config -q
restore_needed=0
if [[ -n "$backup" ]]; then
    if [[ -f "$restore_state/done" ]]; then
        [[ "$(cat "$restore_state/done")" == "$backup_id" ]] || fail "A different backup is already restored."
    else
        [[ ! -e "$restore_state" ]] || fail "An earlier restore stopped. Inspect the isolated destination before retrying."
        restore_needed=1
    fi
    if ((restore_needed)); then
        shopt -s nullglob
        for image in "$backup"/images/*.tar; do "${docker_cmd[@]}" load -i "$image"; done
        shopt -u nullglob
    fi
fi
if [[ "$DEPLOY_MODE" == production ]]; then
    "${docker_cmd[@]}" image inspect "$P4_WORKER_IMAGE" >/dev/null 2>&1 ||
        fail "The pinned frozen Worker image is missing. Load its reviewed artifact."
fi

"${compose[@]}" up -d --wait --wait-timeout "$P4_READY_TIMEOUT" postgres
pg() { "${compose[@]}" exec -T postgres psql -X -U postgres -v ON_ERROR_STOP=1 "$@"; }
product_ready() {
    pg -d "$P4_DB_NAME" -Atc "SELECT to_regclass('history_l1.folders') IS NOT NULL" | grep -qx t
}
if ((restore_needed)); then
    if product_ready || [[ -n "$("${compose[@]}" ps --status running -q api)" ]]; then
        fail "Backup restoration requires a fresh destination, before application startup."
    fi
    mkdir -m 0700 "$restore_state"
    printf '%s\n' "$backup_id" > "$restore_state/pending"
    pg -d postgres --single-transaction < "$backup/roles.sql" >/dev/null 2>&1 ||
        fail "Restoring approved cluster roles failed."
fi

# Format the password as a SQL literal inside psql. It never appears in argv or output.
"${compose[@]}" exec -T postgres sh -ec '
    export P4_KC_DB_PASSWORD="$(cat /run/p4-db/keycloak-password)"
    exec psql -X -U postgres -d postgres -v ON_ERROR_STOP=1
' >/dev/null 2>&1 <<'SQL' || fail "Keycloak database provisioning failed."
\getenv pass P4_KC_DB_PASSWORD
SELECT 'CREATE ROLE keycloak LOGIN NOSUPERUSER NOBYPASSRLS' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='keycloak') \gexec
ALTER ROLE keycloak PASSWORD :'pass';
SELECT 'CREATE DATABASE keycloak OWNER keycloak' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname='keycloak') \gexec
SQL

if ((restore_needed)); then
    "${compose[@]}" exec -T postgres pg_restore -U postgres --exit-on-error --single-transaction -d "$P4_DB_NAME" \
        < "$backup/product.dump" >/dev/null 2>&1 || fail "Product PostgreSQL restore failed."
    "${compose[@]}" exec -T postgres pg_restore -U postgres --exit-on-error --single-transaction -d keycloak \
        < "$backup/keycloak.dump" >/dev/null 2>&1 || fail "Keycloak PostgreSQL restore failed."
    "${compose[@]}" run --rm --no-deps --entrypoint /bin/sh qdrant -ec '
      test -z "$(ls -A /qdrant/storage)" && tar --no-same-owner --no-same-permissions -xf - -C /qdrant/storage
    ' < "$backup/qdrant.tar" >/dev/null 2>&1 || fail "Qdrant restore failed or the volume is populated."
    [[ -z "$(ls -A "$P4_STATE_DIR/sqlite")" ]] || fail "SQLite destination is already populated."
    tar --no-same-owner --no-same-permissions -xf "$backup/sqlite.tar" -C "$P4_STATE_DIR/sqlite"
    chown -R 11001:11001 "$P4_STATE_DIR/sqlite"
    [[ -z "$(find "$P4_STATE_DIR/sqlite" -type f ! -name '*.sqlite3' ! -name '*.sqlite3-wal' ! -name '*.sqlite3-shm' -print -quit)" ]] ||
        fail "SQLite archive contains unsupported files."
    chmod -R u+rwX,go-rwx "$P4_STATE_DIR/sqlite"
    mv "$restore_state/pending" "$restore_state/done"
fi

if [[ "$DEPLOY_MODE" == ip_test ]]; then
    if ! product_ready; then
        pg -d "$P4_DB_NAME" --single-transaction >/dev/null <<'SQL'
-- Only the isolated preview uses this compatibility baseline. It has no production identity surface.
CREATE SCHEMA auth_l1;
CREATE SCHEMA history_l1;
CREATE TABLE auth_l1.owners (owner_id text PRIMARY KEY);
CREATE TABLE history_l1.folders (owner_id text);
SQL
    fi
    history_password="$(cat "$P4_STATE_DIR/api/history-password")"
    # The role password is read through stdin and the psql variable is safely quoted.
    {
        printf "\\set pass '%s'\n" "$history_password"
        cat <<'SQL'
SELECT 'CREATE ROLE history_app LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='history_app') \gexec
ALTER ROLE history_app LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT PASSWORD :'pass';
CREATE SCHEMA IF NOT EXISTS coach_release;
CREATE TABLE IF NOT EXISTS coach_release.ephemeral_target (marker boolean NOT NULL CHECK(marker));
REVOKE ALL ON SCHEMA coach_release FROM PUBLIC, history_app;
SQL
    } | pg -d "$P4_DB_NAME" --single-transaction >/dev/null 2>&1 || fail "Preview role or database marker could not be installed."
    unset history_password
else
    product_ready || fail "Production requires a reviewed Phase 3 baseline (through 017) or its backup."
fi

phase 4 "Build and start Compose; wait for healthy services"
"${compose[@]}" up -d --build --wait --wait-timeout "$P4_READY_TIMEOUT"
phase 5 "Apply and verify migrations 018–022"
"${compose[@]}" run --rm --no-deps migrate
phase 6 "Seed synthetic data only in ip_test"
if [[ "$DEPLOY_MODE" == ip_test ]]; then
    DEPLOY_MODE=ip_test python3 -m scripts.phase4.seed_ephemeral_test_data --emit-sql |
        pg -d "$P4_DB_NAME" >/dev/null 2>&1 || fail "Synthetic data could not be installed."
fi
phase 7 "Run signed production smoke or isolated HTTP preview smoke"
"${compose[@]}" run --rm --no-deps smoke
install -m 0644 /dev/null "$P4_STATE_DIR/proxy/live"
"${compose[@]}" ps
printf 'Browser URL: %s\n' "$P4_PUBLIC_ORIGIN"
