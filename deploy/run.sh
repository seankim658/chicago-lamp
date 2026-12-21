#!/usr/bin/env bash
# Run one command of a batch stage now, the way its service runs, as the
# chicago-lamp user with the stage's settings, memory cap and priority. Run it
# as root once install.sh has installed the units. The command waits for the
# batch lock like the nightly runs, so a run started near 03:07 Chicago time
# holds them up.
#
#   sudo bash deploy/run.sh publish rebuild-manifest
#   sudo bash deploy/run.sh infer run --date 2026-12-18
set -euo pipefail

STAGES=(gtfs compact infer publish)
INSTALL_DIR=/opt/chicago-lamp
CONFIG_DIR=/etc/chicago-lamp
STATE_DIR=/var/lib/chicago-lamp
SERVICE_USER=chicago-lamp
USAGE="usage: sudo bash deploy/run.sh gtfs|compact|infer|publish COMMAND [OPTIONS...]"

fail() {
    echo "run.sh: $1" >&2
    exit 1
}

check_stage() {
    local stage
    for stage in "${STAGES[@]}"; do
        [[ $stage == "$1" ]] && return
    done
    fail "the stage must be gtfs, compact, infer or publish, got '$1'. $USAGE"
}

# The cap comes from the installed unit, so a run by hand never gets more
# memory than the nightly run.
memory_cap() {
    local unit="chicago-lamp-$1.service" cap
    cap=$(systemctl show "$unit" --property=MemoryMax --value)
    [[ $cap =~ ^[0-9]+$ ]] || fail "$unit has no memory cap. Run deploy/install.sh first."
    echo "$cap"
}

main() {
    (($# >= 2)) || fail "name a stage and its command. $USAGE"
    local stage=$1
    shift
    check_stage "$stage"
    [[ $EUID -eq 0 ]] || fail "run it as root, such as with sudo."
    systemd-run --quiet --wait --pipe --collect \
        --uid="$SERVICE_USER" --gid="$SERVICE_USER" --working-directory="$STATE_DIR" \
        --property=EnvironmentFile="$CONFIG_DIR/$stage.env" \
        --property="StateDirectory=chicago-lamp/$stage chicago-lamp/batch" \
        --property=StateDirectoryMode=0700 --property=UMask=0077 --property=PrivateTmp=yes \
        --property=Nice=10 --property=IOSchedulingClass=idle \
        --property=MemoryMax="$(memory_cap "$stage")" \
        "$INSTALL_DIR/.venv/bin/lamp-$stage" "$@"
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    main "$@"
fi
