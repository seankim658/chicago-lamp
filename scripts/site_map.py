"""Draw the website's home page map from a CTA GTFS zip.

The map shows each 'L' line with its name and official colour, each bus route
weighted by how many trips it runs on a weekday, and every bus stop, as SVG path
data in one JSON file. The site fetches the file at run time and shows no map
when it is missing, so the repository never holds CTA's data.

Each route keeps the shape its trips use most in each direction, simplified so
no point moves more than SIMPLIFY_METRES from the real line. Trips are counted
on the first Wednesday with service from the given day. Bus stops are the
stops with no parent station, since every rail platform has one.

Uses only the standard library, so a website build can run it without the
workspace.
"""

import argparse
import csv
import datetime
import io
import json
import math
import re
import sys
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from pathlib import Path
from zoneinfo import ZoneInfo

DESCRIPTION = __doc__.split("\n\n")[0] if __doc__ else ""

RAIL = "1"
BUS = "3"
WEDNESDAY = 2
DAYS_TO_SEARCH = 90
WEEKDAY_COLUMNS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
CHICAGO = ZoneInfo("America/Chicago")

HEX_COLOUR = re.compile(r"^[0-9A-Fa-f]{6}$")
LINE_SUFFIX = " Line"

SIMPLIFY_METRES = 12.0
METRES_PER_DEGREE = 111_320.0
# The site draws the lake and places the line names by hand in these map units, so changing
# the unit, latitude or origin means redrawing both.
MAP_UNIT_METRES = 20.0
MAP_LATITUDE = 41.88
MAP_ORIGIN = (-87.95, 42.10)
MAP_MARGIN = 40
# Upper bounds of each band of weekday trips in one direction, quietest first.
TRIP_BANDS = (30, 60, 100, 150, math.inf)

Point = tuple[float, float]
MapPoint = tuple[int, int]
Direction = tuple[str, str]


class GtfsError(Exception):
    """The GTFS zip lacks something the map needs."""


def main(argv: Sequence[str]) -> int:
    arguments = parse_arguments(argv)
    today = datetime.datetime.now(CHICAGO).date()
    with zipfile.ZipFile(arguments.gtfs_zip) as gtfs:
        day, route_map = build_map(gtfs, today)
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(json.dumps(route_map, separators=(",", ":")), encoding="utf-8")
    sys.stdout.write(f"drew the map with trips counted on {day.isoformat()}\n")
    return 0


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("gtfs_zip", type=Path, help="CTA's GTFS zip")
    parser.add_argument("output", type=Path, help="where to write the map's JSON")
    return parser.parse_args(argv)


def build_map(
    gtfs: zipfile.ZipFile, today: datetime.date
) -> tuple[datetime.date, dict[str, object]]:
    """Return the day trips were counted on and the map's JSON content."""
    day, services = sample_weekday(gtfs, today)
    route_types = read_route_types(gtfs)
    shape_uses, trips_on_day = count_trips(gtfs, route_types, services)
    wanted = most_used_shapes(shape_uses)
    shapes = read_shapes(gtfs, set(wanted))
    rail, bus_bands = sort_lines(wanted, route_types, trips_on_day, shapes)
    every_line = [line for group in [*rail.values(), *bus_bands] for line in group]
    stops = sorted({project(point) for point in read_bus_stops(gtfs)})
    route_map: dict[str, object] = {
        "viewBox": view_box([point for line in every_line for point in line]),
        "rail": rail_json(rail, read_rail_routes(gtfs)),
        "bus": [path_data(band) for band in bus_bands],
        "stops": "".join(f"M{x} {y}h0" for x, y in stops),
    }
    return day, route_map


def sort_lines(
    wanted: dict[str, Direction],
    route_types: dict[str, str],
    trips_on_day: Counter[Direction],
    shapes: dict[str, list[Point]],
) -> tuple[dict[str, list[list[MapPoint]]], list[list[list[MapPoint]]]]:
    """Return the drawn lines of each rail route, and of the bus routes in each band of trips."""
    rail: dict[str, list[list[MapPoint]]] = defaultdict(list)
    bus_bands: list[list[list[MapPoint]]] = [[] for _ in TRIP_BANDS]
    for shape_id, direction in sorted(wanted.items()):
        line = [project(point) for point in simplify(shapes[shape_id], SIMPLIFY_METRES)]
        if route_types[direction[0]] == RAIL:
            rail[direction[0]].append(line)
        else:
            bus_bands[band_of(trips_on_day[direction])].append(line)
    return rail, bus_bands


def rail_json(
    rail: dict[str, list[list[MapPoint]]], routes: dict[str, dict[str, str | None]]
) -> list[dict[str, str | None]]:
    return [
        {"routeId": route_id, **routes[route_id], "path": path_data(lines)}
        for route_id, lines in sorted(rail.items())
    ]


def rows(gtfs: zipfile.ZipFile, name: str) -> Iterator[dict[str, str]]:
    if name not in gtfs.namelist():
        raise GtfsError(f"the GTFS zip must contain {name}")
    with gtfs.open(name) as raw:
        yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))


def parse_date(text: str) -> datetime.date:
    return datetime.date.fromisoformat(text)


def sample_weekday(gtfs: zipfile.ZipFile, today: datetime.date) -> tuple[datetime.date, set[str]]:
    """Return the first Wednesday from today with service, and the services that run on it."""
    calendar = list(rows(gtfs, "calendar.txt"))
    exceptions = (
        list(rows(gtfs, "calendar_dates.txt")) if "calendar_dates.txt" in gtfs.namelist() else []
    )
    start = max(today, min((parse_date(row["start_date"]) for row in calendar), default=today))
    for offset in range(DAYS_TO_SEARCH):
        day = start + datetime.timedelta(days=offset)
        if day.weekday() == WEDNESDAY and (services := services_on(day, calendar, exceptions)):
            return day, services
    raise GtfsError(
        f"the GTFS zip must have service on a Wednesday within {DAYS_TO_SEARCH} days of {start}"
    )


def services_on(
    day: datetime.date, calendar: list[dict[str, str]], exceptions: list[dict[str, str]]
) -> set[str]:
    column = WEEKDAY_COLUMNS[day.weekday()]
    services = {
        row["service_id"]
        for row in calendar
        if row[column] == "1"
        and parse_date(row["start_date"]) <= day <= parse_date(row["end_date"])
    }
    stamp = day.strftime("%Y%m%d")
    for row in exceptions:
        if row["date"] != stamp:
            continue
        if row["exception_type"] == "1":
            services.add(row["service_id"])
        elif row["exception_type"] == "2":
            services.discard(row["service_id"])
    return services


def read_route_types(gtfs: zipfile.ZipFile) -> dict[str, str]:
    return {
        row["route_id"]: row["route_type"]
        for row in rows(gtfs, "routes.txt")
        if row["route_type"] in (RAIL, BUS)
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


def count_trips(
    gtfs: zipfile.ZipFile, route_types: dict[str, str], services: set[str]
) -> tuple[dict[Direction, Counter[str]], Counter[Direction]]:
    """Count each direction's trips by shape in the whole feed, and its trips on the sample day."""
    shape_uses: dict[Direction, Counter[str]] = defaultdict(Counter)
    trips_on_day: Counter[Direction] = Counter()
    for row in rows(gtfs, "trips.txt"):
        if row["route_id"] not in route_types or not row.get("shape_id"):
            continue
        direction = (row["route_id"], row.get("direction_id", ""))
        shape_uses[direction][row["shape_id"]] += 1
        if row["service_id"] in services:
            trips_on_day[direction] += 1
    return shape_uses, trips_on_day


def most_used_shapes(shape_uses: dict[Direction, Counter[str]]) -> dict[str, Direction]:
    return {counts.most_common(1)[0][0]: direction for direction, counts in shape_uses.items()}


def read_shapes(gtfs: zipfile.ZipFile, wanted: set[str]) -> dict[str, list[Point]]:
    points: dict[str, list[tuple[int, Point]]] = defaultdict(list)
    for row in rows(gtfs, "shapes.txt"):
        if row["shape_id"] in wanted:
            point = (float(row["shape_pt_lon"]), float(row["shape_pt_lat"]))
            points[row["shape_id"]].append((int(row["shape_pt_sequence"]), point))
    return {
        shape_id: [point for _sequence, point in sorted(pts)] for shape_id, pts in points.items()
    }


def read_bus_stops(gtfs: zipfile.ZipFile) -> list[Point]:
    return [
        (float(row["stop_lon"]), float(row["stop_lat"]))
        for row in rows(gtfs, "stops.txt")
        if row.get("location_type", "") in ("", "0") and not row.get("parent_station")
    ]


def band_of(trips: int) -> int:
    return next(index for index, bound in enumerate(TRIP_BANDS) if trips < bound)


def project(point: Point) -> MapPoint:
    """Place a longitude and latitude on the map, in units of MAP_UNIT_METRES."""
    lon, lat = point
    origin_lon, origin_lat = MAP_ORIGIN
    east = (lon - origin_lon) * METRES_PER_DEGREE * math.cos(math.radians(MAP_LATITUDE))
    south = (origin_lat - lat) * METRES_PER_DEGREE
    return round(east / MAP_UNIT_METRES), round(south / MAP_UNIT_METRES)


def view_box(points: list[MapPoint]) -> str:
    if not points:
        raise GtfsError("the GTFS zip must have at least one rail or bus shape")
    xs = [x for x, _y in points]
    ys = [y for _x, y in points]
    width = max(xs) - min(xs) + 2 * MAP_MARGIN
    height = max(ys) - min(ys) + 2 * MAP_MARGIN
    return f"{min(xs) - MAP_MARGIN} {min(ys) - MAP_MARGIN} {width} {height}"


def path_data(lines: list[list[MapPoint]]) -> str:
    """Join lines into one path, dropping repeated points and lines drawn twice."""
    seen: set[tuple[MapPoint, ...]] = set()
    parts: list[str] = []
    for line in lines:
        points = tuple(
            point for index, point in enumerate(line) if index == 0 or point != line[index - 1]
        )
        if len(points) < 2 or points in seen or points[::-1] in seen:
            continue
        seen.add(points)
        parts.append("M" + " ".join(f"{x} {y}" for x, y in points))
    return "".join(parts)


def simplify(line: list[Point], tolerance: float) -> list[Point]:
    """Drop points that lie within tolerance metres of the line through their neighbours."""
    if len(line) < 3:
        return line
    keep = [False] * len(line)
    keep[0] = keep[-1] = True
    stack = [(0, len(line) - 1)]
    while stack:
        start, end = stack.pop()
        index, distance = farthest_point(line, start, end)
        if distance > tolerance:
            keep[index] = True
            stack.extend([(start, index), (index, end)])
    return [point for point, kept in zip(line, keep, strict=True) if kept]


def farthest_point(line: list[Point], start: int, end: int) -> tuple[int, float]:
    best_index, best_distance = start, 0.0
    for index in range(start + 1, end):
        distance = distance_to_segment(line[index], line[start], line[end])
        if distance > best_distance:
            best_index, best_distance = index, distance
    return best_index, best_distance


def distance_to_segment(point: Point, a: Point, b: Point) -> float:
    px, py = to_metres(point)
    ax, ay = to_metres(a)
    bx, by = to_metres(b)
    dx, dy = bx - ax, by - ay
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_squared))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def to_metres(point: Point) -> Point:
    lon, lat = point
    return lon * METRES_PER_DEGREE * math.cos(math.radians(MAP_LATITUDE)), lat * METRES_PER_DEGREE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
