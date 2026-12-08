"""List the website's 'L' stations and platforms from a CTA GTFS zip.

The station check's recording page asks observers for their platform, so it
needs each station's platforms, the lines that stop at each one, and where
those lines' trains go. The site fetches the file at run time, so the
repository never holds CTA's data.

A platform's label is the last bracketed part of its name, such as Elevated
in "Clark/Lake (Elevated)", since CTA gives several platforms of a station
the same name. For each line at a platform, the destinations are its most
common stop headsign and any other headsign with at least half as many trips
there, which keeps both branches of a line and drops short turns. Trips are
counted across the whole schedule, so a destination served only at weekends
still counts.

Uses only the standard library, so a website build can run it without the
workspace.
"""

import argparse
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from site_map import RAIL, GtfsError, rows

DESCRIPTION = __doc__.split("\n\n")[0] if __doc__ else ""

# A destination is kept when its trips are at least this share of the most common one's.
DESTINATION_SHARE = 0.5
LAST_BRACKETS = re.compile(r"\(([^()]*)\)\s*$")
HEX_COLOUR = re.compile(r"^[0-9A-Fa-f]{6}$")
LINE_SUFFIX = " Line"

# Trips counted for one line at one platform, by stop headsign.
HeadsignCounts = dict[tuple[str, str], Counter[str]]


@dataclass(frozen=True)
class Stop:
    name: str
    parent_station: str


@dataclass(frozen=True)
class LineAtPlatform:
    route_id: str
    trips: int
    destinations: list[str]


@dataclass(frozen=True)
class Platform:
    stop_id: str
    label: str | None
    lines: list[LineAtPlatform]


def main(argv: Sequence[str]) -> int:
    arguments = parse_arguments(argv)
    with zipfile.ZipFile(arguments.gtfs_zip) as gtfs:
        platform_list = build_platform_list(gtfs)
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(
        json.dumps(platform_list, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    stations = platform_list["stations"]
    count = len(stations) if isinstance(stations, list) else 0
    sys.stdout.write(f"listed the platforms of {count} stations\n")
    return 0


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("gtfs_zip", type=Path, help="CTA's GTFS zip")
    parser.add_argument("output", type=Path, help="where to write the platform list's JSON")
    return parser.parse_args(argv)


def build_platform_list(gtfs: zipfile.ZipFile) -> dict[str, object]:
    """Return the platform list's JSON content."""
    routes = read_rail_routes(gtfs)
    trip_routes = read_rail_trips(gtfs, set(routes))
    counts = count_headsigns(gtfs, trip_routes)
    stops = read_stops(gtfs)
    used_routes = {route_id for _stop_id, route_id in counts}
    return {
        "lines": {route_id: routes[route_id] for route_id in sorted(used_routes)},
        "stations": stations_of(counts, stops),
    }


def read_rail_routes(gtfs: zipfile.ZipFile) -> dict[str, dict[str, str | None]]:
    """Return each rail route's display name and colour."""
    return {
        row["route_id"]: {"name": line_name(row), "color": line_colour(row.get("route_color", ""))}
        for row in rows(gtfs, "routes.txt")
        if row["route_type"] == RAIL
    }


def line_name(route: dict[str, str]) -> str:
    """Return a name such as Brown for "Brown Line", or the short name or ID without one."""
    long_name = route.get("route_long_name", "").strip()
    if long_name.endswith(LINE_SUFFIX):
        long_name = long_name.removesuffix(LINE_SUFFIX).strip()
    return long_name or route.get("route_short_name", "").strip() or route["route_id"]


def line_colour(text: str) -> str | None:
    """Return a GTFS colour as "#RRGGBB", or None when it isn't one."""
    return f"#{text.upper()}" if HEX_COLOUR.match(text) else None


def read_rail_trips(gtfs: zipfile.ZipFile, rail_routes: set[str]) -> dict[str, str]:
    return {
        row["trip_id"]: row["route_id"]
        for row in rows(gtfs, "trips.txt")
        if row["route_id"] in rail_routes
    }


def count_headsigns(gtfs: zipfile.ZipFile, trip_routes: dict[str, str]) -> HeadsignCounts:
    """Count each rail line's trips at each platform, by stop headsign."""
    counts: HeadsignCounts = defaultdict(Counter)
    for row in rows(gtfs, "stop_times.txt"):
        route_id = trip_routes.get(row["trip_id"])
        if route_id is not None:
            counts[(row["stop_id"], route_id)][row.get("stop_headsign", "").strip()] += 1
    return counts


def read_stops(gtfs: zipfile.ZipFile) -> dict[str, Stop]:
    return {
        row["stop_id"]: Stop(row["stop_name"].strip(), row.get("parent_station", "").strip())
        for row in rows(gtfs, "stops.txt")
    }


def stations_of(counts: HeadsignCounts, stops: dict[str, Stop]) -> list[dict[str, object]]:
    """Group the platforms with rail trips under their stations, sorted by name."""
    lines_at: dict[str, list[LineAtPlatform]] = defaultdict(list)
    for (stop_id, route_id), headsigns in counts.items():
        line = LineAtPlatform(route_id, headsigns.total(), destinations(headsigns))
        lines_at[stop_id].append(line)
    platforms_at: dict[str, list[Platform]] = defaultdict(list)
    for stop_id, lines in lines_at.items():
        stop = stops.get(stop_id)
        if stop is None or stop.parent_station not in stops:
            raise GtfsError(f"rail stop {stop_id} must have a parent station in stops.txt")
        busiest_first = sorted(lines, key=lambda line: (-line.trips, line.route_id))
        platforms_at[stop.parent_station].append(
            Platform(stop_id, platform_label(stop.name), busiest_first)
        )
    stations = sorted(platforms_at.items(), key=lambda item: (stops[item[0]].name, item[0]))
    return [
        station_json(station_id, stops[station_id].name, platforms)
        for station_id, platforms in stations
    ]


def station_json(station_id: str, name: str, platforms: list[Platform]) -> dict[str, object]:
    ordered = sorted(platforms, key=lambda platform: (platform.label or "", platform.stop_id))
    return {
        "stationId": station_id,
        "name": name,
        "platforms": [
            {
                "stopId": platform.stop_id,
                "label": platform.label,
                "lines": [
                    {"routeId": line.route_id, "destinations": line.destinations}
                    for line in platform.lines
                ],
            }
            for platform in ordered
        ],
    }


def platform_label(name: str) -> str | None:
    match = LAST_BRACKETS.search(name)
    label = match.group(1).strip() if match else ""
    return label or None


def destinations(headsigns: Counter[str]) -> list[str]:
    named = [(trips, headsign) for headsign, trips in headsigns.items() if headsign]
    if not named:
        return []
    most = max(trips for trips, _headsign in named)
    kept = [(trips, headsign) for trips, headsign in named if trips >= most * DESTINATION_SHARE]
    return [headsign for _trips, headsign in sorted(kept, key=lambda item: (-item[0], item[1]))]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
