#!/usr/bin/env bash
# Build the website, with the home page map and the recording page's platform
# list drawn from CTA's current schedule, and the home page chart's trains read
# from a published events file. deploy_site.sh runs it before uploading the
# site. When a download fails, or a file can't be made from it, the site builds
# without that file.
set -euo pipefail

SCHEDULE_URL="https://www.transitchicago.com/downloads/sch_data/google_transit.zip"
# The day the home page chart shows.
TRAINS_DATE="2026-12-23"
TRAINS_URL="https://data.chicago-lamp.com/rail/events/$TRAINS_DATE.parquet"
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
map_file="$repo_root/site/static/map.json"
platforms_file="$repo_root/site/static/platforms.json"
trains_file="$repo_root/site/static/trains.json"
downloads="$(mktemp -d)"
trap 'rm -rf "$downloads"' EXIT

warn() { echo "build_site.sh: $1, so the site builds without $2" >&2; }

download() { curl --fail --silent --show-error --location --retry 3 --output "$2" "$1"; }

draw_schedule_files() {
    local schedule="$downloads/schedule.zip"
    if ! download "$SCHEDULE_URL" "$schedule"; then
        warn "CTA's schedule could not be downloaded" "the map or the platform list"
        return
    fi
    python3 "$repo_root/scripts/site_map.py" "$schedule" "$map_file" ||
        warn "the map could not be drawn" "it"
    python3 "$repo_root/scripts/site_platforms.py" "$schedule" "$platforms_file" ||
        warn "the platform list could not be drawn" "it"
}

# The events file is Parquet, which needs the workspace's DuckDB, so this runs through uv.
draw_chart_file() {
    local events="$downloads/rail.parquet"
    if ! download "$TRAINS_URL" "$events"; then
        warn "the rail events of $TRAINS_DATE could not be downloaded" "the chart"
        return
    fi
    uv run --project "$repo_root" --locked --all-packages \
        python "$repo_root/scripts/site_trains.py" "$events" "$trains_file" ||
        warn "the chart's trains could not be listed" "the chart"
}

rm -f "$map_file" "$platforms_file" "$trains_file"
draw_schedule_files
draw_chart_file

cd "$repo_root/site"
pnpm run build
