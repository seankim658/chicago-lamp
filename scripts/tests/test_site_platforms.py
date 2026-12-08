import json
import zipfile
from pathlib import Path

import pytest
from site_map import GtfsError
from site_platforms import build_platform_list, main

ROUTES = (
    "route_id,route_short_name,route_long_name,route_type,route_color\n"
    "Blue,,Blue Line,1,00a1de\n"
    "G,,Green Line,1,009B3A\n"
    "Brn,,Brown Line,1,\n"
    "Red,,Red Line,1,C60C30\n"
    "Y,,Yellow Line,1,F9E300\n"
    "22,22,Clark,3,\n"
)
STOPS = (
    "stop_id,stop_name,parent_station\n"
    "40380,Clark/Lake,\n"
    "30074,Clark/Lake (Elevated),40380\n"
    "30075,Clark/Lake (Elevated),40380\n"
    "30374,Clark/Lake (Subway),40380\n"
    "40630,Clark/Division,\n"
    "30122,Clark/Division,40630\n"
    "1850,Clark & Lake,\n"
)


def trips_at(stop_id: str, route_id: str, headsigns: dict[str, int]) -> list[tuple[str, str, str]]:
    """Return one (route, stop, headsign) visit per trip."""
    return [
        (route_id, stop_id, headsign)
        for headsign, trips in headsigns.items()
        for _trip in range(trips)
    ]


CLARK_LAKE_VISITS = (
    trips_at("30074", "G", {"Cottage Grove": 4, "Ashland/63rd": 4})
    + trips_at("30074", "Brn", {"Loop": 2})
    + trips_at("30075", "Brn", {"Kimball": 3})
    + trips_at("30374", "Blue", {"Forest Park": 8, "UIC-Halsted": 3, "Racine": 1})
    + trips_at("30122", "Red", {"Howard": 5})
    + trips_at("1850", "22", {"Howard": 9})
)


def write_gtfs(
    path: Path,
    visits: list[tuple[str, str, str]] = CLARK_LAKE_VISITS,
    stops: str = STOPS,
) -> Path:
    trips = ["route_id,service_id,trip_id"]
    stop_times = ["trip_id,stop_id,stop_sequence,stop_headsign"]
    for index, (route_id, stop_id, headsign) in enumerate(visits):
        trips.append(f"{route_id},WK,t{index}")
        stop_times.append(f"t{index},{stop_id},1,{headsign}")
    with zipfile.ZipFile(path, "w") as gtfs:
        gtfs.writestr("routes.txt", ROUTES)
        gtfs.writestr("stops.txt", stops)
        gtfs.writestr("trips.txt", "\n".join(trips) + "\n")
        gtfs.writestr("stop_times.txt", "\n".join(stop_times) + "\n")
    return path


def platform_list(path: Path) -> dict[str, object]:
    with zipfile.ZipFile(path) as gtfs:
        return build_platform_list(gtfs)


def platforms_of(listing: dict[str, object], name: str) -> list[dict[str, object]]:
    stations = listing["stations"]
    assert isinstance(stations, list)
    station = next(station for station in stations if station["name"] == name)
    platforms: list[dict[str, object]] = station["platforms"]
    return platforms


def lines_at(listing: dict[str, object], stop_id: str) -> list[dict[str, object]]:
    stations = listing["stations"]
    assert isinstance(stations, list)
    for station in stations:
        for platform in station["platforms"]:
            if platform["stopId"] == stop_id:
                lines: list[dict[str, object]] = platform["lines"]
                return lines
    raise AssertionError(f"no platform {stop_id}")


def test_both_branches_of_a_line_are_kept(tmp_path: Path) -> None:
    listing = platform_list(write_gtfs(tmp_path / "gtfs.zip"))

    green = lines_at(listing, "30074")[0]

    assert green == {"routeId": "G", "destinations": ["Ashland/63rd", "Cottage Grove"]}


def test_short_turns_with_under_half_the_trips_are_dropped(tmp_path: Path) -> None:
    listing = platform_list(write_gtfs(tmp_path / "gtfs.zip"))

    blue = lines_at(listing, "30374")[0]

    assert blue["destinations"] == ["Forest Park"]


def test_a_destination_with_exactly_half_the_trips_is_kept(tmp_path: Path) -> None:
    visits = trips_at("30374", "Blue", {"Forest Park": 6, "UIC-Halsted": 3})
    listing = platform_list(write_gtfs(tmp_path / "gtfs.zip", visits))

    blue = lines_at(listing, "30374")[0]

    assert blue["destinations"] == ["Forest Park", "UIC-Halsted"]


def test_a_line_without_headsigns_has_no_destinations(tmp_path: Path) -> None:
    visits = trips_at("30374", "Blue", {"": 4})
    listing = platform_list(write_gtfs(tmp_path / "gtfs.zip", visits))

    assert lines_at(listing, "30374") == [{"routeId": "Blue", "destinations": []}]


def test_the_busiest_line_at_a_platform_comes_first(tmp_path: Path) -> None:
    listing = platform_list(write_gtfs(tmp_path / "gtfs.zip"))

    route_ids = [line["routeId"] for line in lines_at(listing, "30074")]

    assert route_ids == ["G", "Brn"]


def test_platforms_are_labelled_by_the_last_brackets_in_their_name(tmp_path: Path) -> None:
    listing = platform_list(write_gtfs(tmp_path / "gtfs.zip"))

    labels = [(p["stopId"], p["label"]) for p in platforms_of(listing, "Clark/Lake")]

    assert labels == [("30074", "Elevated"), ("30075", "Elevated"), ("30374", "Subway")]


def test_a_platform_name_without_brackets_has_no_label(tmp_path: Path) -> None:
    listing = platform_list(write_gtfs(tmp_path / "gtfs.zip"))

    assert platforms_of(listing, "Clark/Division")[0]["label"] is None


def test_stations_are_sorted_by_name_and_bus_stops_left_out(tmp_path: Path) -> None:
    listing = platform_list(write_gtfs(tmp_path / "gtfs.zip"))
    stations = listing["stations"]
    assert isinstance(stations, list)

    assert [(s["stationId"], s["name"]) for s in stations] == [
        ("40630", "Clark/Division"),
        ("40380", "Clark/Lake"),
    ]


def test_only_lines_that_stop_somewhere_are_listed_with_name_and_colour(tmp_path: Path) -> None:
    listing = platform_list(write_gtfs(tmp_path / "gtfs.zip"))

    assert listing["lines"] == {
        "Blue": {"name": "Blue", "color": "#00A1DE"},
        "Brn": {"name": "Brown", "color": None},
        "G": {"name": "Green", "color": "#009B3A"},
        "Red": {"name": "Red", "color": "#C60C30"},
    }


def test_a_rail_stop_without_a_parent_station_is_named(tmp_path: Path) -> None:
    stops = STOPS.replace("30122,Clark/Division,40630", "30122,Clark/Division,")

    with pytest.raises(GtfsError, match="30122"):
        platform_list(write_gtfs(tmp_path / "gtfs.zip", stops=stops))


def test_a_missing_file_is_named(tmp_path: Path) -> None:
    path = tmp_path / "gtfs.zip"
    with zipfile.ZipFile(path, "w") as gtfs:
        gtfs.writestr("routes.txt", ROUTES)

    with pytest.raises(GtfsError, match=r"trips\.txt"):
        platform_list(path)


def test_main_writes_the_list_as_json(tmp_path: Path) -> None:
    output = tmp_path / "static" / "platforms.json"

    status = main([str(write_gtfs(tmp_path / "gtfs.zip")), str(output)])

    assert status == 0
    assert json.loads(output.read_text(encoding="utf-8")) == platform_list(tmp_path / "gtfs.zip")
