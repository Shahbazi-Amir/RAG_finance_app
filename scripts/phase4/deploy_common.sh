#!/usr/bin/env bash
# Sourced by the deployment tools. Never source the deployment env file.
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"

fail() { printf '%s\n' "$*" >&2; exit 1; }

load_deployment() {
    [[ -f "$1" ]] || fail "An existing --env-file is required."
    local settings line
    env_file="$(cd -- "$(dirname -- "$1")" && pwd -P)/$(basename -- "$1")"
    settings="$((cd "$root" && python3 -m infra.phase4.deploy_config env "$env_file") )" ||
        fail "Invalid deployment settings."
    while IFS= read -r line; do export "$line"; done <<< "$settings"
    unset COMPOSE_PROFILES COMPOSE_PROJECT_NAME DOCKER_HOST DOCKER_CONTEXT
    docker_cmd=(docker --host unix:///var/run/docker.sock)
    compose=("${docker_cmd[@]}" compose --env-file "$env_file" -f "$root/infra/phase4/docker-compose.phase4.yml")
    [[ "$DEPLOY_MODE" != production ]] || compose+=(--profile production)
}
