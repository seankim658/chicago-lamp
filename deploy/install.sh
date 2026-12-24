#!/usr/bin/env bash
# Install or update Chicago LAMP's services from the checkout at /opt/chicago-lamp.
# Run it as root after every update of the checkout. The services run as the
# chicago-lamp user, which can read the code but not change it.
#
# A first run creates the user and writes each service's settings file to
# /etc/chicago-lamp, then stops so they can be filled in. Later runs build the
# environment, install the units, start the timers and restart the collector.
set -euo pipefail

INSTALL_DIR=/opt/chicago-lamp
CONFIG_DIR=/etc/chicago-lamp
UNIT_DIR=/etc/systemd/system
SERVICE_USER=chicago-lamp
SETTINGS=(collector uploader gtfs compact infer publish)
TIMERS=(
    chicago-lamp-health.timer chicago-lamp-uploader.timer
    chicago-lamp-gtfs.timer chicago-lamp-compact.timer
)
# A run of one of these keeps the code it started with for up to hours, so an
# update waits until none is running rather than stopping it.
BATCH_SERVICES=(
    chicago-lamp-gtfs.service chicago-lamp-compact.service
    chicago-lamp-infer.service chicago-lamp-publish.service chicago-lamp-rebuild.service
)

fail() {
    echo "install.sh: $1" >&2
    exit 1
}

check_host() {
    [[ $EUID -eq 0 ]] || fail "run it as root, such as with sudo."
    [[ $REPO == "$INSTALL_DIR" ]] || fail "run it from the checkout at $INSTALL_DIR, not $REPO."
    command -v uv >/dev/null ||
        fail "root cannot find uv. Install it where root can run it, as deploy/README.md describes."
    [[ -x /usr/bin/python3.12 ]] || fail "Python 3.12 is missing. Install it with apt install python3.12."
    [[ -f /usr/share/zoneinfo/America/Chicago ]] ||
        fail "the America/Chicago time zone is missing. Install it with apt install tzdata."
    [[ $(timedatectl show --property=NTPSynchronized --value) == yes ]] ||
        fail "the clock is not synchronized, and every poll time comes from it. Turn on NTP first."
}

check_checkout() {
    local changes
    changes=$(repo_git status --porcelain) || fail "git cannot read the checkout at $REPO."
    [[ -z $changes ]] ||
        fail "the checkout has uncommitted changes, so no commit describes the code. Commit them first."
}

check_no_batch_run() {
    local service
    for service in "${BATCH_SERVICES[@]}"; do
        if systemctl is-active --quiet "$service"; then
            fail "$service is running. Run this again when it finishes."
        fi
    done
}

# Git refuses to work as root in a checkout another user owns unless told to
# trust it, so every git command here trusts this checkout alone.
repo_git() {
    git -c safe.directory="$REPO" -C "$REPO" "$@"
}

ensure_user() {
    id -u "$SERVICE_USER" >/dev/null 2>&1 && return
    useradd --system --user-group --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"
    echo "Created the $SERVICE_USER user."
}

# Each service reads its own settings file, readable by root only. systemd
# reads it before the service starts as the service user.
ensure_settings_files() {
    install -d -m 0755 "$CONFIG_DIR"
    local name file
    local created=()
    for name in "${SETTINGS[@]}"; do
        file="$CONFIG_DIR/$name.env"
        [[ -f $file ]] && continue
        install -m 0600 -o root -g root "$REPO/deploy/$name.env.example" "$file"
        created+=("$file")
    done
    if ((${#created[@]} > 0)); then
        fail "wrote ${created[*]}. Fill in the settings, then run this again."
    fi
}

stop_timers() {
    systemctl stop "${TIMERS[@]}" chicago-lamp-uploader.service 2>/dev/null || true
}

# The environment belongs to the checkout's owner, like the checkout, and uses
# the system Python, so nothing in it points into a home folder. Most changes
# leave a package's version alone, so uv would keep the old code without a
# reinstall.
sync_environment() {
    local owner package
    local reinstall=()
    owner=$(stat -c %U "$REPO")
    for package in "$REPO"/packages/*/*/; do
        reinstall+=(--reinstall-package "$(basename "$package")")
    done
    sudo -u "$owner" -H env UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy \
        "$(command -v uv)" sync --project "$REPO" --locked --no-dev --all-packages \
        --no-editable --python /usr/bin/python3.12 "${reinstall[@]}" ||
        fail "uv sync failed, so the timers stay stopped. Fix the error, then run this again."
}

install_units() {
    install -m 0644 "$REPO"/deploy/systemd/* "$UNIT_DIR"/
    systemctl daemon-reload
}

# A restart misses a poll or two of each feed, which the next polls can't make up.
start_services() {
    systemctl enable --now "${TIMERS[@]}"
    systemctl enable chicago-lamp-collector.service
    systemctl restart chicago-lamp-collector.service
    systemctl list-timers --no-pager "${TIMERS[@]}"
    echo "Installed commit $(repo_git rev-parse --short HEAD) and restarted the collector."
}

main() {
    cd "$REPO"
    check_host
    check_checkout
    check_no_batch_run
    ensure_user
    ensure_settings_files
    stop_timers
    sync_environment
    install_units
    start_services
}

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
main
