from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date
from pathlib import Path

import duckdb
import lamp_duck
import pytest
from lamp_duck import identifier, quote
from lamp_infer.tables import BUS_PINGS, RAIL_PINGS
from lamp_schemas import (
    ARRIVAL_WINDOW_COLUMNS,
    BUS_PATTERN_TABLE,
    BUS_VEHICLE_TABLE,
    EVENT_COLUMNS,
    GTFSRT_TRIP_UPDATE_TABLE,
    GTFSRT_VEHICLE_POSITION_TABLE,
    SERVICE_DATE_COLUMNS,
    SERVICE_DATES_KEY,
    TRAIN_POSITION_TABLE,
    Column,
    ColumnType,
    Feed,
    Mode,
    compacted_key,
    event_key,
    gtfs_table_key,
    rail_arrival_window_key,
)
from lamp_storage import LocalStore

Ping = dict[str, object]


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "bucket")


@pytest.fixture
def work_dir(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    work.mkdir()
    return work


def create_table(
    connection: duckdb.DuckDBPyConnection,
    name: str,
    columns: Sequence[Column],
    rows: Sequence[Sequence[object]],
) -> None:
    """A table with the columns and rows, typed as a stage would write them."""
    definition = ", ".join(
        f"{identifier(column.name)} {column.type.duckdb_type}" for column in columns
    )
    connection.execute(f"CREATE TABLE {identifier(name)} ({definition})")
    if rows:
        marks = ", ".join("?" for _ in columns)
        # The marks are constants, and values are parameters.
        connection.executemany(f"INSERT INTO {identifier(name)} VALUES ({marks})", rows)  # noqa: S608


def ping_rows(columns: Sequence[Column], pings: Sequence[Ping]) -> list[list[object]]:
    """Each ping's values in column order, with unset fields null."""
    return [[ping.get(column.name) for column in columns] for ping in pings]


def parquet(folder: Path, columns: Sequence[Column], rows: Sequence[Sequence[object]]) -> bytes:
    """A Parquet file with the columns and rows, as a stage would write it."""
    path = folder / "staged.parquet"
    with duckdb.connect() as connection:
        connection.execute("SET TimeZone = 'UTC'")
        create_table(connection, "staged", columns, rows)
        connection.execute(f"COPY staged TO {quote(str(path))} (FORMAT parquet)")
    data = path.read_bytes()
    path.unlink()
    return data


@pytest.fixture
def put_pings(store: LocalStore, tmp_path: Path) -> Callable[..., None]:
    """Store a collection date's compacted bus file holding the pings, unset fields null.

    Columns named in drop are left out, as in a file compacted by older code.
    """

    def put(day: date, *pings: Ping, drop: Sequence[str] = ()) -> None:
        columns = [column for column in BUS_VEHICLE_TABLE.columns if column.name not in drop]
        rows = ping_rows(columns, pings)
        store.put(compacted_key(Feed.BUS_VEHICLES, day), parquet(tmp_path, columns, rows))

    return put


@pytest.fixture
def put_positions(store: LocalStore, tmp_path: Path) -> Callable[..., None]:
    """Store a collection date's compacted GTFS-Realtime vehicle positions, unset fields null."""

    def put(day: date, *positions: Ping) -> None:
        columns = GTFSRT_VEHICLE_POSITION_TABLE.columns
        rows = ping_rows(columns, positions)
        key = compacted_key(Feed.GTFSRT_VEHICLE_POSITIONS, day)
        store.put(key, parquet(tmp_path, columns, rows))

    return put


@pytest.fixture
def put_trip_updates(store: LocalStore, tmp_path: Path) -> Callable[..., None]:
    """Store a collection date's compacted GTFS-Realtime trip updates, unset fields null."""

    def put(day: date, *updates: Ping) -> None:
        columns = GTFSRT_TRIP_UPDATE_TABLE.columns
        rows = ping_rows(columns, updates)
        store.put(compacted_key(Feed.GTFSRT_TRIP_UPDATES, day), parquet(tmp_path, columns, rows))

    return put


@pytest.fixture
def put_trains(store: LocalStore, tmp_path: Path) -> Callable[..., None]:
    """Store a collection date's compacted train file holding the pings, unset fields null.

    Columns named in drop are left out, as in a file compacted by older code.
    """

    def put(day: date, *pings: Ping, drop: Sequence[str] = ()) -> None:
        columns = [column for column in TRAIN_POSITION_TABLE.columns if column.name not in drop]
        rows = ping_rows(columns, pings)
        store.put(compacted_key(Feed.TRAIN_POSITIONS, day), parquet(tmp_path, columns, rows))

    return put


# The GTFS columns inference reads, each text as the schedule archive writes it.
GTFS_COLUMNS = {
    "routes": ("route_id", "route_type"),
    "stops": ("stop_id", "parent_station"),
    "trips": ("route_id", "direction_id", "direction", "trip_id", "service_id", "schd_trip_id"),
    "stop_times": (
        "trip_id",
        "stop_sequence",
        "arrival_time",
        "departure_time",
        "stop_id",
        "stop_headsign",
    ),
}


@pytest.fixture
def put_rail_events(store: LocalStore, tmp_path: Path) -> Callable[..., None]:
    """Store a service date's rail event file holding the events, unset fields null."""

    def put(day: date, *events: Ping) -> None:
        rows = ping_rows(
            EVENT_COLUMNS, [{"service_date": day, "mode": "rail", **e} for e in events]
        )
        store.put(event_key(Mode.RAIL, day), parquet(tmp_path, EVENT_COLUMNS, rows))

    return put


@pytest.fixture
def put_arrival_windows(store: LocalStore, tmp_path: Path) -> Callable[..., None]:
    """Store a service date's rail arrival window file holding the windows, unset fields null."""

    def put(day: date, *windows: Ping) -> None:
        rows = ping_rows(ARRIVAL_WINDOW_COLUMNS, [{"service_date": day, **w} for w in windows])
        store.put(rail_arrival_window_key(day), parquet(tmp_path, ARRIVAL_WINDOW_COLUMNS, rows))

    return put


@pytest.fixture
def put_gtfs(store: LocalStore, tmp_path: Path) -> Callable[..., None]:
    """Store a GTFS version's tables, each holding the rows given for it and empty otherwise.

    Each row lists its table's columns in GTFS_COLUMNS order, and columns past
    the end of a short row are null. Columns named in drop are left out of
    every table.
    """

    def put(
        version: str,
        drop: Sequence[str] = (),
        **rows: Sequence[Sequence[object]],
    ) -> None:
        for table, names in GTFS_COLUMNS.items():
            kept = [index for index, name in enumerate(names) if name not in drop]
            columns = [Column(names[index], ColumnType.TEXT) for index in kept]
            values = [
                [row[index] if index < len(row) else None for index in kept]
                for row in rows.get(table, ())
            ]
            store.put(gtfs_table_key(version, table), parquet(tmp_path, columns, values))

    return put


@pytest.fixture
def put_service_dates(
    store: LocalStore, tmp_path: Path, put_gtfs: Callable[..., None]
) -> Callable[..., None]:
    """Store the service date map, and empty GTFS tables for each version it maps.

    Each date runs the services given for it, and none when none are given. A
    version the schedule archive maps always has its tables, so call put_gtfs
    afterwards to give a version rows.
    """

    def put(
        mapped: Sequence[tuple[date, str]], services: Mapping[date, Sequence[str]] | None = None
    ) -> None:
        running = services or {}
        rows = [(day, version, list(running.get(day, ()))) for day, version in mapped]
        store.put(SERVICE_DATES_KEY, parquet(tmp_path, SERVICE_DATE_COLUMNS, rows))
        for version in {version for _, version in mapped}:
            put_gtfs(version)

    return put


@pytest.fixture
def ping_connection(tmp_path: Path) -> Iterator[Callable[..., duckdb.DuckDBPyConnection]]:
    """Make a connection whose bus ping view holds the pings, as a gathered date's does."""
    made: list[duckdb.DuckDBPyConnection] = []

    def make(*pings: Ping) -> duckdb.DuckDBPyConnection:
        connection = lamp_duck.connect(tmp_path, 256)
        made.append(connection)
        columns = BUS_VEHICLE_TABLE.columns
        create_table(connection, "staged_pings", columns, ping_rows(columns, pings))
        # Each ping's collection date is its poll's Chicago date, as its file's would be.
        collection_date = "CAST(timezone('America/Chicago', poll_time_utc) AS DATE)"
        # The view name and expression are constants, so nothing is injected.
        connection.execute(
            f"CREATE VIEW {BUS_PINGS} AS "  # noqa: S608
            f"SELECT *, {collection_date} AS collection_date FROM staged_pings"
        )
        return connection

    yield make
    for connection in made:
        connection.close()


@pytest.fixture
def train_connection(tmp_path: Path) -> Iterator[Callable[..., duckdb.DuckDBPyConnection]]:
    """Make a connection whose rail ping view holds the pings, as a gathered date's does."""
    made: list[duckdb.DuckDBPyConnection] = []

    def make(*pings: Ping) -> duckdb.DuckDBPyConnection:
        connection = lamp_duck.connect(tmp_path, 256)
        made.append(connection)
        columns = TRAIN_POSITION_TABLE.columns
        create_table(connection, "staged_trains", columns, ping_rows(columns, pings))
        # Each ping's collection date is its poll's Chicago date, as its file's would be.
        collection_date = "CAST(timezone('America/Chicago', poll_time_utc) AS DATE)"
        # The view name and expression are constants, so nothing is injected.
        connection.execute(
            f"CREATE VIEW {RAIL_PINGS} AS "  # noqa: S608
            f"SELECT *, {collection_date} AS collection_date FROM staged_trains"
        )
        return connection

    yield make
    for connection in made:
        connection.close()


@pytest.fixture
def put_patterns(store: LocalStore, tmp_path: Path) -> Callable[..., None]:
    """Store a collection date's compacted pattern file holding the points, unset fields null.

    Columns named in drop are left out, as in a file compacted by older code.
    """

    def put(day: date, *points: Ping, drop: Sequence[str] = ()) -> None:
        columns = [column for column in BUS_PATTERN_TABLE.columns if column.name not in drop]
        rows = ping_rows(columns, points)
        store.put(compacted_key(Feed.BUS_PATTERNS, day), parquet(tmp_path, columns, rows))

    return put
