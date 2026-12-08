#!/usr/bin/env bash
# Build the website for Cloudflare Pages, with the home page map and the
# recording page's platform list drawn from CTA's current schedule. Pages runs
# it from site/ as its build command. When the schedule can't be downloaded,
# or either file can't be drawn from it, the site builds without that file.
set -euo pipefail

SCHEDULE_URL="https://www.transitchicago.com/downloads/sch_data/google_transit.zip"
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
map_file="$repo_root/site/static/map.json"
platforms_file="$repo_root/site/static/platforms.json"
schedule="$(mktemp)"
trap 'rm -f "$schedule"' EXIT

rm -f "$map_file" "$platforms_file"
if curl --fail --silent --show-error --location --retry 3 --output "$schedule" "$SCHEDULE_URL"; then
    python3 "$repo_root/scripts/site_map.py" "$schedule" "$map_file" ||
        echo "build_site.sh: the map could not be drawn, so the site builds without it" >&2
    python3 "$repo_root/scripts/site_platforms.py" "$schedule" "$platforms_file" ||
        echo "build_site.sh: the platform list could not be drawn, so the site builds without it" >&2
else
    echo "build_site.sh: CTA's schedule could not be downloaded, so the site builds without the map or the platform list" >&2
fi

cd "$repo_root/site"
pnpm run build
