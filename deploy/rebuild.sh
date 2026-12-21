#!/usr/bin/env bash
# Rebuild dates with compaction, then inference, then publishing, the way the
# nightly runs build them. Run it as root. Each date is YYYY-MM-DD or an
# inclusive range START..END, such as 2026-12-11..2026-12-20.
#
# The rebuild runs in the background as chicago-lamp-rebuild.service, so it
# carries on after you log out. It stops at the first stage that fails, so no
# stage reads files that a failed one left behind. --from infer or --from
# publish starts at that stage, for a change that leaves the earlier stages'
# files as they are. --foreground runs it in this shell instead.
set -euo pipefail

STAGES=(compact infer publish)
INSTALL_DIR=/opt/chicago-lamp
UNIT=chicago-lamp-rebuild.service
USAGE="usage: sudo bash deploy/rebuild.sh [--from compact|infer|publish] [--foreground] DATE..."
DATE='^[0-9]{4}-[0-9]{2}-[0-9]{2}$'

fail() {
    echo "rebuild.sh: $1" >&2
    exit 1
}

# The date tools of macOS and Linux take different options, so the calendar
# is worked out here instead.
days_in_month() {
    local year=$((10#$1)) month=$((10#$2))
    case $month in
    4 | 6 | 9 | 11) echo 30 ;;
    2)
        if ((year % 4 == 0 && (year % 100 != 0 || year % 400 == 0))); then
            echo 29
        else
            echo 28
        fi
        ;;
    *) echo 31 ;;
    esac
}

check_date() {
    local month day
    if [[ $1 =~ $DATE ]]; then
        month=$((10#${1:5:2}))
        day=$((10#${1:8:2}))
        if ((month >= 1 && month <= 12 && day >= 1)) &&
            ((day <= $(days_in_month "${1:0:4}" "$month"))); then
            return
        fi
    fi
    fail "each date must be a real date such as 2026-12-18, got '$1'."
}

next_day() {
    local year=$((10#${1:0:4})) month=$((10#${1:5:2})) day=$((10#${1:8:2}))
    day=$((day + 1))
    if ((day > $(days_in_month "$year" "$month"))); then
        day=1
        month=$((month + 1))
    fi
    if ((month > 12)); then
        month=1
        year=$((year + 1))
    fi
    printf '%04d-%02d-%02d\n' "$year" "$month" "$day"
}

# Print each date that the arguments name, one a line, oldest first within a range.
expand_dates() {
    local argument start end day
    (($# > 0)) || fail "name the dates to rebuild. $USAGE"
    for argument in "$@"; do
        if [[ $argument == *..* ]]; then
            start=${argument%%..*}
            end=${argument##*..}
            check_date "$start"
            check_date "$end"
            [[ ! $start > $end ]] || fail "a range must start on or before its end, got '$argument'."
            day=$start
            while [[ ! $day > $end ]]; do
                echo "$day"
                day=$(next_day "$day")
            done
        else
            check_date "$argument"
            echo "$argument"
        fi
    done
}

# Print the stages from the one named, in the order they run.
stages_from() {
    local index
    for index in "${!STAGES[@]}"; do
        if [[ ${STAGES[index]} == "$1" ]]; then
            echo "${STAGES[@]:index}"
            return
        fi
    done
    fail "--from must name compact, infer or publish, got '$1'."
}

rebuild() {
    local stages=$1
    shift
    local date_options=() day stage
    for day in "$@"; do
        date_options+=(--date "$day")
    done
    for stage in $stages; do
        echo "rebuild: running $stage"
        bash "$INSTALL_DIR/deploy/run.sh" "$stage" run "${date_options[@]}" ||
            fail "$stage failed, so the stages after it did not run."
    done
    echo "rebuild: every stage succeeded"
}

main() {
    local start=compact foreground=0 stages
    local arguments=()
    while (($# > 0)); do
        case $1 in
        --from)
            (($# >= 2)) || fail "--from needs a stage. $USAGE"
            start=$2
            shift 2
            ;;
        --foreground)
            foreground=1
            shift
            ;;
        *)
            arguments+=("$1")
            shift
            ;;
        esac
    done
    stages=$(stages_from "$start")
    local listed dates
    listed=$(expand_dates "${arguments[@]}")
    mapfile -t dates <<<"$listed"
    [[ $EUID -eq 0 ]] || fail "run it as root, such as with sudo."

    if ((foreground)); then
        rebuild "$stages" "${dates[@]}"
        return
    fi
    if systemctl is-active --quiet "$UNIT"; then
        fail "a rebuild is already running. Follow it with: journalctl -u $UNIT -f"
    fi
    systemd-run --quiet --collect --unit="$UNIT" \
        bash "$INSTALL_DIR/deploy/rebuild.sh" --foreground --from "$start" "${dates[@]}"
    echo "Started rebuilding ${#dates[@]} dates. Follow it with: journalctl -u $UNIT -f"
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    main "$@"
fi
