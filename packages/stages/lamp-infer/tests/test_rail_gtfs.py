from collections.abc import Callable, Iterator
from pathlib import Path

import duckdb
import lamp_duck
import pytest
from lamp_infer.inputs import InputFiles, InvalidInputError
from lamp_infer.rail_gtfs import RailGtfsCounts, load_rail_gtfs_ids
from lamp_infer.tables import (
    GTFS_RAIL_DIRECTIONS,
    GTFS_RAIL_PLATFORM_DIRECTIONS,
    GTFS_RAIL_PLATFORMS,
    GTFS_RAIL_ROUTE_STATIONS,
    GTFS_RAIL_ROUTES,
)
from lamp_storage import LocalStore

VERSION = "ddbf306e" + "0" * 56

PutGtfs = Callable[..., None]
Load = Callable[[str | None], RailGtfsCounts]

# Howard and Jarvis on the Red Line, each with a platform per direction, and
# Howard's terminal platform, which trains leave in both directions. Route 22
# is a bus whose stop has no parent station.
ROUTES = [("Red", "1"), ("22", "3")]
STOPS = [
    ("40900", None),
    ("30173", "40900"),
    ("30174", "40900"),
    ("30175", "40900"),
    ("41190", None),
    ("30227", "41190"),
    ("30228", "41190"),
    ("1001", None),
]
TRIPS = [
    ("Red", "0", "South", "south"),
    ("Red", "1", "North", "north"),
    ("22", "0", "North", "bus"),
]
STOP_TIMES = [
    ("south", "1", None, None, "30175"),
    ("south", "2", None, None, "30227"),
    ("north", "1", None, None, "30228"),
    ("north", "2", None, None, "30174"),
    ("north", "3", None, None, "30175"),
    ("bus", "1", None, None, "1001"),
]


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    with lamp_duck.connect(tmp_path, 256) as made:
        yield made


@pytest.fixture
def load(connection: duckdb.DuckDBPyConnection, store: LocalStore, tmp_path: Path) -> Load:
    folder = tmp_path / "downloads"
    folder.mkdir()

    def run(version: str | None) -> RailGtfsCounts:
        return load_rail_gtfs_ids(connection, InputFiles(store, connection, folder), version)

    return run


@pytest.fixture
def red_line(put_gtfs: PutGtfs) -> None:
    put_gtfs(VERSION, routes=ROUTES, stops=STOPS, trips=TRIPS, stop_times=STOP_TIMES)


def rows(connection: duckdb.DuckDBPyConnection, table: str) -> list[tuple[object, ...]]:
    # The table name is a constant, so nothing is injected.
    return connection.execute(f"SELECT * FROM {table} ORDER BY ALL").fetchall()  # noqa: S608


@pytest.mark.usefixtures("red_line")
def test_only_rail_routes_and_the_platforms_their_trips_stop_at_are_kept(
    load: Load, connection: duckdb.DuckDBPyConnection
) -> None:
    load(VERSION)

    assert rows(connection, GTFS_RAIL_ROUTES) == [("Red",)]
    assert rows(connection, GTFS_RAIL_PLATFORMS) == [
        ("30174", "40900"),
        ("30175", "40900"),
        ("30227", "41190"),
        ("30228", "41190"),
    ]


@pytest.mark.usefixtures("red_line")
def test_a_platform_takes_its_trips_direction_unless_both_directions_use_it(
    load: Load, connection: duckdb.DuckDBPyConnection
) -> None:
    counts = load(VERSION)

    assert rows(connection, GTFS_RAIL_PLATFORM_DIRECTIONS) == [
        ("Red", "30174", 1),
        ("Red", "30227", 0),
        ("Red", "30228", 1),
    ]
    assert (counts.one_way_platforms, counts.two_way_platforms) == (3, 1)


@pytest.mark.usefixtures("red_line")
def test_a_route_lists_each_station_its_trips_stop_at_once(
    load: Load, connection: duckdb.DuckDBPyConnection
) -> None:
    counts = load(VERSION)

    assert rows(connection, GTFS_RAIL_ROUTE_STATIONS) == [("Red", "40900"), ("Red", "41190")]
    assert counts == RailGtfsCounts(1, 4, 3, 1, 2)


def test_a_platform_a_trip_of_another_route_uses_takes_each_routes_own_direction(
    load: Load, connection: duckdb.DuckDBPyConnection, put_gtfs: PutGtfs
) -> None:
    trips = [("Brn", "0", "South", "brown"), ("P", "1", "North", "purple")]
    stop_times = [("brown", "1", None, None, "30255"), ("purple", "1", None, None, "30255")]
    stops = [("30255", "41320")]
    put_gtfs(
        VERSION, routes=[("Brn", "1"), ("P", "1")], stops=stops, trips=trips, stop_times=stop_times
    )

    load(VERSION)

    assert rows(connection, GTFS_RAIL_PLATFORM_DIRECTIONS) == [
        ("Brn", "30255", 0),
        ("P", "30255", 1),
    ]


def test_a_trip_with_an_unknown_direction_id_fails_naming_it(load: Load, put_gtfs: PutGtfs) -> None:
    put_gtfs(VERSION, routes=ROUTES, trips=[("Red", "2", "North", "odd")])

    with pytest.raises(InvalidInputError, match="direction_id '2', not 0 or 1"):
        load(VERSION)


def test_a_stops_table_without_parent_stations_fails_naming_it(
    load: Load, put_gtfs: PutGtfs
) -> None:
    put_gtfs(VERSION, drop=["parent_station"])

    key = f"gtfs/tables/{VERSION}/stops.parquet"
    with pytest.raises(InvalidInputError, match=f"{key} lacks the columns parent_station"):
        load(VERSION)


def test_a_date_without_a_version_has_empty_tables(
    load: Load, connection: duckdb.DuckDBPyConnection
) -> None:
    counts = load(None)

    assert counts == RailGtfsCounts(0, 0, 0, 0, 0)
    tables = (
        GTFS_RAIL_ROUTES,
        GTFS_RAIL_PLATFORMS,
        GTFS_RAIL_PLATFORM_DIRECTIONS,
        GTFS_RAIL_ROUTE_STATIONS,
    )
    for table in tables:
        assert rows(connection, table) == []


@pytest.mark.usefixtures("red_line")
def test_only_the_rail_tables_are_left_and_the_downloads_removed(
    load: Load, connection: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    load(VERSION)

    tables = {name for (name,) in connection.execute("SHOW TABLES").fetchall()}
    assert tables == {
        GTFS_RAIL_ROUTES,
        GTFS_RAIL_PLATFORMS,
        GTFS_RAIL_PLATFORM_DIRECTIONS,
        GTFS_RAIL_DIRECTIONS,
        GTFS_RAIL_ROUTE_STATIONS,
    }
    assert list((tmp_path / "downloads").iterdir()) == []


def test_a_direction_has_the_one_name_its_trips_share(
    load: Load, connection: duckdb.DuckDBPyConnection, put_gtfs: PutGtfs
) -> None:
    trips = [
        ("Red", "0", "South", "south"),
        ("Red", "1", "North", "north"),
        ("Brn", "0", "0", "numbered"),
        ("G", "0", "South", "one name"),
        ("G", "0", "East", "another name"),
        ("Y", "1", None, "unnamed"),
    ]
    put_gtfs(VERSION, routes=[(route, "1") for route in ("Red", "Brn", "G", "Y")], trips=trips)

    load(VERSION)

    assert rows(connection, GTFS_RAIL_DIRECTIONS) == [("Red", 0, "South"), ("Red", 1, "North")]
