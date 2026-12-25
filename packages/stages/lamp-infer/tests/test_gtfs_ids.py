from collections.abc import Callable, Iterator
from pathlib import Path

import duckdb
import lamp_duck
import pytest
from lamp_infer.gtfs_ids import GtfsIdCounts, load_gtfs_ids
from lamp_infer.inputs import InputFiles, InvalidInputError, MissingInputError
from lamp_infer.tables import GTFS_BUS_DIRECTIONS, GTFS_BUS_ROUTES, GTFS_STOPS
from lamp_storage import LocalStore

VERSION = "ddbf306e" + "0" * 56

PutGtfs = Callable[..., None]


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    with lamp_duck.connect(tmp_path, 256) as made:
        yield made


@pytest.fixture
def load(
    connection: duckdb.DuckDBPyConnection, store: LocalStore, tmp_path: Path
) -> Callable[[str | None], GtfsIdCounts]:
    folder = tmp_path / "downloads"
    folder.mkdir()

    def run(version: str | None) -> GtfsIdCounts:
        return load_gtfs_ids(connection, InputFiles(store, connection, folder), version)

    return run


Load = Callable[[str | None], GtfsIdCounts]


def rows(connection: duckdb.DuckDBPyConnection, table: str) -> list[tuple[object, ...]]:
    # The table name is a constant, so nothing is injected.
    return connection.execute(f"SELECT * FROM {table} ORDER BY ALL").fetchall()  # noqa: S608


def test_only_bus_routes_are_kept(
    load: Load, connection: duckdb.DuckDBPyConnection, put_gtfs: PutGtfs
) -> None:
    put_gtfs(VERSION, routes=[("22", "3"), ("Red", "1"), (None, "3")])

    counts = load(VERSION)

    assert rows(connection, GTFS_BUS_ROUTES) == [("22",)]
    assert counts.bus_routes == 1


def test_every_stop_is_kept_once(
    load: Load, connection: duckdb.DuckDBPyConnection, put_gtfs: PutGtfs
) -> None:
    put_gtfs(VERSION, stops=[("1001",), ("1001",), ("40380",), (None,)])

    counts = load(VERSION)

    assert rows(connection, GTFS_STOPS) == [("1001",), ("40380",)]
    assert counts.stops == 2


def test_a_direction_is_named_as_bus_tracker_names_it(
    load: Load, connection: duckdb.DuckDBPyConnection, put_gtfs: PutGtfs
) -> None:
    trips = [("22", "0", "North"), ("22", "0", "North"), ("22", "1", "South")]
    put_gtfs(VERSION, routes=[("22", "3")], trips=trips)

    counts = load(VERSION)

    assert rows(connection, GTFS_BUS_DIRECTIONS) == [
        ("22", "Northbound", 0, "North"),
        ("22", "Southbound", 1, "South"),
    ]
    assert counts.bus_directions == 2


def test_a_direction_with_both_direction_ids_has_none_and_is_counted(
    load: Load, connection: duckdb.DuckDBPyConnection, put_gtfs: PutGtfs
) -> None:
    trips = [("22", "0", "North"), ("22", "1", "North"), ("22", "1", "South")]
    put_gtfs(VERSION, routes=[("22", "3")], trips=trips)

    counts = load(VERSION)

    assert rows(connection, GTFS_BUS_DIRECTIONS) == [("22", "Southbound", 1, "South")]
    assert counts.ambiguous_directions == 1


def test_trips_without_a_direction_or_its_id_say_nothing(
    load: Load, connection: duckdb.DuckDBPyConnection, put_gtfs: PutGtfs
) -> None:
    trips = [("22", "0", "North"), ("22", "1", None), ("22", None, "North")]
    put_gtfs(VERSION, routes=[("22", "3")], trips=trips)

    counts = load(VERSION)

    assert rows(connection, GTFS_BUS_DIRECTIONS) == [("22", "Northbound", 0, "North")]
    assert counts.ambiguous_directions == 0


def test_directions_of_routes_of_other_modes_are_left_out(
    load: Load, connection: duckdb.DuckDBPyConnection, put_gtfs: PutGtfs
) -> None:
    put_gtfs(VERSION, routes=[("Red", "1")], trips=[("Red", "0", "North")])

    load(VERSION)

    assert rows(connection, GTFS_BUS_DIRECTIONS) == []


def test_a_direction_id_other_than_0_or_1_fails_naming_it(load: Load, put_gtfs: PutGtfs) -> None:
    put_gtfs(VERSION, routes=[("22", "3")], trips=[("22", "2", "North")])

    with pytest.raises(InvalidInputError, match=f"version {VERSION} .* direction_id '2', not 0"):
        load(VERSION)


def test_a_table_without_a_column_it_needs_fails_naming_both(load: Load, put_gtfs: PutGtfs) -> None:
    put_gtfs(VERSION, drop=["direction"])

    key = f"gtfs/tables/{VERSION}/trips.parquet"
    with pytest.raises(InvalidInputError, match=f"{key} lacks the columns direction"):
        load(VERSION)


def test_a_missing_table_fails_naming_it(load: Load, store: LocalStore, put_gtfs: PutGtfs) -> None:
    put_gtfs(VERSION)
    key = f"gtfs/tables/{VERSION}/stops.parquet"
    store.delete(key)

    with pytest.raises(MissingInputError, match=f"{key} is not in storage"):
        load(VERSION)


def test_a_date_without_a_version_has_empty_tables(
    load: Load, connection: duckdb.DuckDBPyConnection
) -> None:
    counts = load(None)

    assert counts == GtfsIdCounts(0, 0, 0, 0)
    for table in (GTFS_BUS_ROUTES, GTFS_STOPS, GTFS_BUS_DIRECTIONS):
        assert rows(connection, table) == []


def test_the_downloaded_tables_are_removed(load: Load, tmp_path: Path, put_gtfs: PutGtfs) -> None:
    put_gtfs(VERSION)

    load(VERSION)

    assert list((tmp_path / "downloads").iterdir()) == []
