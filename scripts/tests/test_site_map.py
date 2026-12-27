import datetime
import json
import zipfile
from pathlib import Path

import pytest
from site_map import (
    TRIP_BANDS,
    GtfsError,
    build_map,
    main,
    path_data,
    project,
    simplify,
)

# A Monday, so the first Wednesday from it is 2026-12-09.
TODAY = datetime.date(2026, 12, 7)

CALENDAR = (
    "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
    "WK,1,1,1,1,1,0,0,20000101,20991231\n"
    "SA,0,0,0,0,0,1,0,20000101,20991231\n"
)
ROUTES = (
    "route_id,route_long_name,route_type,route_color\n"
    "red,Red Line,1,c60c30\n"
    "brn,Brown Line,1,\n"
    "9,Ashland,3,\n"
    "22,Clark,3,\n"
    "metra,Metra,2,\n"
)
SHAPES = (
    "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
    "red_main,41.90,-87.63,2\n"
    "red_main,41.80,-87.63,1\n"
    "red_short,41.85,-87.63,1\n"
    "red_short,41.88,-87.63,2\n"
    "brn_out,41.96,-87.70,1\n"
    "brn_out,41.88,-87.63,2\n"
    "brn_back,41.88,-87.63,1\n"
    "brn_back,41.96,-87.70,2\n"
    "nine,41.80,-87.66,1\n"
    "nine,41.95,-87.66,2\n"
    "twentytwo,41.90,-87.64,1\n"
    "twentytwo,42.00,-87.66,2\n"
    "metra,41.70,-87.70,1\n"
    "metra,41.75,-87.70,2\n"
)
STOPS = (
    "stop_id,stop_lat,stop_lon,location_type,parent_station\n"
    "1,41.80,-87.66,0,\n"
    "2,41.95,-87.66,,\n"
    "30001,41.88,-87.63,0,40001\n"
    "40001,41.88,-87.63,1,\n"
)


def trips_file(nine_weekday_trips: int) -> str:
    lines = ["route_id,service_id,trip_id,direction_id,shape_id"]
    lines += [f"red,WK,r{i},0,red_main" for i in range(3)]
    lines.append("red,WK,r9,0,red_short")
    lines += ["brn,WK,b1,0,brn_out", "brn,WK,b2,1,brn_back"]
    lines += [f"9,WK,n{i},0,nine" for i in range(nine_weekday_trips)]
    lines += [f"9,SA,s{i},0,nine" for i in range(200)]
    lines.append("22,WK,t1,1,twentytwo")
    lines.append("metra,WK,m1,0,metra")
    return "\n".join(lines) + "\n"


def write_gtfs(path: Path, nine_weekday_trips: int = 40, calendar_dates: str | None = None) -> Path:
    with zipfile.ZipFile(path, "w") as gtfs:
        gtfs.writestr("calendar.txt", CALENDAR)
        gtfs.writestr("routes.txt", ROUTES)
        gtfs.writestr("trips.txt", trips_file(nine_weekday_trips))
        gtfs.writestr("shapes.txt", SHAPES)
        gtfs.writestr("stops.txt", STOPS)
        if calendar_dates is not None:
            gtfs.writestr("calendar_dates.txt", calendar_dates)
    return path


def draw(path: Path) -> tuple[datetime.date, dict[str, object]]:
    with zipfile.ZipFile(path) as gtfs:
        return build_map(gtfs, TODAY)


def line_path(*points: tuple[float, float]) -> str:
    return "M" + " ".join(f"{x} {y}" for x, y in (project(point) for point in points))


def test_trips_are_counted_on_the_first_wednesday_from_today(tmp_path: Path) -> None:
    day, _route_map = draw(write_gtfs(tmp_path / "gtfs.zip"))

    assert day == datetime.date(2026, 12, 9)


def test_a_wednesday_whose_service_is_removed_is_skipped(tmp_path: Path) -> None:
    removed = "service_id,date,exception_type\nWK,20261209,2\n"

    day, _route_map = draw(write_gtfs(tmp_path / "gtfs.zip", calendar_dates=removed))

    assert day == datetime.date(2026, 12, 16)


def test_a_bus_route_is_banded_by_its_weekday_trips_alone(tmp_path: Path) -> None:
    _day, route_map = draw(write_gtfs(tmp_path / "gtfs.zip", nine_weekday_trips=40))
    nine = line_path((-87.66, 41.80), (-87.66, 41.95))

    bands = route_map["bus"]

    assert isinstance(bands, list)
    assert len(bands) == len(TRIP_BANDS)
    assert bands[1] == nine


def test_a_busier_route_lands_in_a_wider_band(tmp_path: Path) -> None:
    _day, route_map = draw(write_gtfs(tmp_path / "gtfs.zip", nine_weekday_trips=160))
    bands = route_map["bus"]

    assert isinstance(bands, list)
    assert bands[4] == line_path((-87.66, 41.80), (-87.66, 41.95))


def test_each_direction_keeps_its_most_used_shape_in_stop_order(tmp_path: Path) -> None:
    _day, route_map = draw(write_gtfs(tmp_path / "gtfs.zip"))

    rail = route_map["rail"]
    assert isinstance(rail, list)
    assert rail[1]["path"] == line_path((-87.63, 41.80), (-87.63, 41.90))


def test_each_rail_line_is_drawn_apart_with_its_name_and_colour(tmp_path: Path) -> None:
    _day, route_map = draw(write_gtfs(tmp_path / "gtfs.zip"))

    assert route_map["rail"] == [
        {
            "routeId": "brn",
            "name": "Brown",
            "color": None,
            "path": line_path((-87.63, 41.88), (-87.70, 41.96)),
        },
        {
            "routeId": "red",
            "name": "Red",
            "color": "#C60C30",
            "path": line_path((-87.63, 41.80), (-87.63, 41.90)),
        },
    ]


def test_routes_that_are_neither_rail_nor_bus_are_left_out(tmp_path: Path) -> None:
    _day, route_map = draw(write_gtfs(tmp_path / "gtfs.zip"))
    metra = line_path((-87.70, 41.70), (-87.70, 41.75))

    assert metra not in json.dumps(route_map)


def test_only_stops_without_a_parent_station_are_bus_stops(tmp_path: Path) -> None:
    _day, route_map = draw(write_gtfs(tmp_path / "gtfs.zip"))
    stops = sorted([project((-87.66, 41.80)), project((-87.66, 41.95))])

    assert route_map["stops"] == "".join(f"M{x} {y}h0" for x, y in stops)


def test_a_missing_file_is_named(tmp_path: Path) -> None:
    path = tmp_path / "gtfs.zip"
    with zipfile.ZipFile(path, "w") as gtfs:
        gtfs.writestr("calendar.txt", CALENDAR)

    with pytest.raises(GtfsError, match=r"routes\.txt"):
        draw(path)


def test_a_feed_without_a_wednesday_of_service_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "gtfs.zip"
    weekend_only = CALENDAR.replace("WK,1,1,1,1,1", "WK,0,0,0,0,0")
    with zipfile.ZipFile(path, "w") as gtfs:
        gtfs.writestr("calendar.txt", weekend_only)

    with pytest.raises(GtfsError, match="Wednesday"):
        draw(path)


def test_a_line_drawn_both_ways_is_kept_once() -> None:
    there = [(0, 0), (10, 0), (10, 10)]

    assert path_data([there, there[::-1]]) == "M0 0 10 0 10 10"


def test_repeated_points_and_single_points_are_dropped() -> None:
    assert path_data([[(0, 0), (0, 0), (5, 5)], [(7, 7)]]) == "M0 0 5 5"


def test_points_near_a_straight_line_are_simplified_away() -> None:
    nearly_straight = [(-87.6, 41.80), (-87.6, 41.85), (-87.60001, 41.90), (-87.6, 41.95)]
    corner = [(-87.6, 41.80), (-87.6, 41.90), (-87.5, 41.90)]

    assert simplify(nearly_straight, 12.0) == [(-87.6, 41.80), (-87.6, 41.95)]
    assert simplify(corner, 12.0) == corner


def test_main_writes_the_map_as_json(tmp_path: Path) -> None:
    output = tmp_path / "static" / "map.json"

    assert main([str(write_gtfs(tmp_path / "gtfs.zip")), str(output)]) == 0

    route_map = json.loads(output.read_text(encoding="utf-8"))
    assert set(route_map) == {"viewBox", "rail", "bus", "stops"}
