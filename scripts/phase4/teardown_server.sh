#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/deploy_common.sh"
env_file= confirmed=0
while (($#)); do
    case "$1" in
        --env-file) (($# >= 2)) || fail "--env-file requires a path"; env_file=$2; shift ;;
        --confirm-destroy) confirmed=1 ;;
        *) fail "Unknown teardown option." ;;
    esac
    shift
done
((confirmed)) || fail "Refusing to delete volumes without --confirm-destroy."
load_deployment "$env_file"
[[ "$DEPLOY_MODE" == ip_test ]] || fail "Production teardown is disabled."
[[ "$(uname -s)" == Linux && "$(id -u)" == 0 ]] || fail "Teardown requires Linux host administrator privileges."
(cd "$root" && python3 -m infra.phase4.deploy_config destroy "$env_file")
exec 8>"/run/lock/$P4_PROJECT.lock"
flock -n 8 || fail "Another operation is using this Compose project."
"${compose[@]}" --profile ops down --volumes --remove-orphans
rm -rf --one-file-system -- "$P4_STATE_DIR"
printf 'Destroyed isolated preview project %s.\n' "$P4_PROJECT"
