import io
import json
import zipfile
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_duck import quote
from lamp_infer.day import DayInference, ModeWork, Workspace
from lamp_infer.rail_day import RailGathering
from lamp_infer.rail_events import RailEventOutput
from lamp_schemas import (
    GTFSRT_VEHICLE_POSITION_TABLE,
    SERVICE_DATE_COLUMNS,
    SERVICE_DATES_KEY,
    TRAIN_POSITION_TABLE,
    Feed,
    Mode,
    compacted_key,
    event_key,
    gtfs_table_key,
)
from lamp_storage import LocalStore
from record_inference_day import RecordError, record, zip_bytes

DAY = date(2026, 11, 28)
VERSION = "ddbf306e" + "0" * 56
FOLDER = "infer/2026-11-28/"
# 9 a.m. in Chicago on DAY, as prdt_utc holds it.
MORNING = datetime(2026, 11, 28, 15, tzinfo=UTC)
# 11:30 p.m. in Chicago the night before.
LATE = datetime(2026, 11, 28, 5, 30, tzinfo=UTC)

KEEP = {
    "runs": [{"line": "blue", "rn": "207"}],
    "windows": [
        {"line": "org", "start": "2026-11-27T23:00:00-06:00", "end": "2026-11-28T01:00:00-06:00"}
    ],
}

# Each station's platform the made-up trains use.
PLATFORMS = {"40001": "30011", "40002": "30021", "40003": "30031", "40004": "30041"}

# Name and DuckDB type of each column.
Columns = Sequence[tuple[str, str]]
Ping = dict[str, object]

TRAIN_COLUMNS = [(column.name, column.type.duckdb_type) for column in TRAIN_POSITION_TABLE.columns]
POSITION_COLUMNS = [
    (column.name, column.type.duckdb_type) for column in GTFSRT_VEHICLE_POSITION_TABLE.columns
]
SERVICE_COLUMNS = [(column.name, column.type.duckdb_type) for column in SERVICE_DATE_COLUMNS]
GTFS: dict[str, tuple[tuple[str, ...], list[tuple[str | None, ...]]]] = {
    "routes": (("route_id", "route_type"), [("Blue", "1"), ("Org", "1"), ("22", "3")]),
    "trips": (
        ("route_id", "direction_id", "trip_id", "service_id"),
        [("Blue", "0", "b1", "s"), ("22", "0", "x1", "s")],
    ),
    "stop_times": (
        ("trip_id", "stop_sequence", "stop_id", "arrival_time", "departure_time"),
        [
            ("b1", "1", "30011", "09:00:00", "09:00:00"),
            ("b1", "2", "30021", "09:01:00", "09:01:00"),
            ("b1", "3", "30031", "09:02:00", "09:02:00"),
            ("x1", "1", "1500", "09:00:00", "09:00:00"),
        ],
    ),
    "stops": (
        ("stop_id", "parent_station"),
        [
            ("30011", "40001"),
            ("30021", "40002"),
            ("30031", "40003"),
            ("40001", None),
            ("40002", None),
            ("40003", None),
            ("1500", None),
            ("39999", "40009"),
        ],
    ),
}


def ping(line: str, rn: str, instant: datetime, station: str = "40001") -> Ping:
    return {
        "line": line,
        "rn": rn,
        "prdt_utc": instant,
        "poll_time_utc": instant,
        "raw_path": f"raw/{line}/{rn}/{instant.isoformat()}",
        "nextStaId": station,
        "nextStpId": PLATFORMS[station],
        "destNm": "Forest Park",
    }


def trip(line: str, rn: str, start: datetime) -> list[Ping]:
    """A run heading for each of four stations in turn, 30 seconds apart."""
    stations = ("40001", "40002", "40003", "40004")
    return [
        ping(line, rn, start + timedelta(seconds=30 * index), station)
        for index, station in enumerate(stations)
    ]


def position(route_id: str, rn: str, instant: datetime, trip_id: str = "b1") -> Ping:
    """A train's GTFS-Realtime position, naming its line as GTFS-Realtime writes it."""
    return {
        "vehicle_id": rn,
        "trip_route_id": route_id,
        "trip_trip_id": trip_id,
        "trip_start_date": "20261128",
        "trip_start_time": "09:00:00",
        "timestamp_utc": instant,
    }


def parquet(folder: Path, columns: Columns, rows: Sequence[Sequence[object]]) -> bytes:
    path = folder / "staged.parquet"
    definition = ", ".join(f'"{name}" {kind}' for name, kind in columns)
    with duckdb.connect() as connection:
        connection.execute("SET TimeZone = 'UTC'")
        connection.execute(f"CREATE TABLE staged ({definition})")
        if rows:
            marks = ", ".join("?" for _ in columns)
            connection.executemany(f"INSERT INTO staged VALUES ({marks})", rows)  # noqa: S608
        connection.execute(f"COPY staged TO {quote(str(path))} (FORMAT parquet)")
    data = path.read_bytes()
    path.unlink()
    return data


def put_trains(store: LocalStore, folder: Path, day: date, pings: Sequence[Ping]) -> None:
    rows = [[each.get(name) for name, _ in TRAIN_COLUMNS] for each in pings]
    store.put(compacted_key(Feed.TRAIN_POSITIONS, day), parquet(folder, TRAIN_COLUMNS, rows))


def put_positions(store: LocalStore, folder: Path, day: date, positions: Sequence[Ping]) -> None:
    rows = [[each.get(name) for name, _ in POSITION_COLUMNS] for each in positions]
    key = compacted_key(Feed.GTFSRT_VEHICLE_POSITIONS, day)
    store.put(key, parquet(folder, POSITION_COLUMNS, rows))


@pytest.fixture
def bucket(tmp_path: Path) -> LocalStore:
    """A store holding everything rail inference reads for DAY, and trains to leave out."""
    store = LocalStore(tmp_path / "bucket")
    put_trains(store, tmp_path, DAY - timedelta(days=1), [ping("blue", "207", LATE)])
    pings = [
        *trip("blue", "207", MORNING),
        *trip("blue", "999", MORNING),
        ping("org", "720", LATE),
        ping("org", "720", MORNING),
        ping("red", "830", LATE),
    ]
    put_trains(store, tmp_path, DAY, pings)
    tomorrow = MORNING + timedelta(days=1)
    put_trains(store, tmp_path, DAY + timedelta(days=1), [ping("blue", "207", tomorrow)])
    positions = [
        position("Blue", "207", MORNING + timedelta(seconds=30)),
        position("Blue", "999", MORNING + timedelta(seconds=30)),
        position("Org", "720", LATE),
        position("Org", "720", MORNING),
    ]
    put_positions(store, tmp_path, DAY, positions)
    put_positions(store, tmp_path, DAY + timedelta(days=1), [position("Blue", "207", tomorrow)])
    services = [(DAY, VERSION, ["s"])]
    store.put(SERVICE_DATES_KEY, parquet(tmp_path, SERVICE_COLUMNS, services))
    for table, (names, rows) in GTFS.items():
        columns = [(name, "VARCHAR") for name in names]
        store.put(gtfs_table_key(VERSION, table), parquet(tmp_path, columns, rows))
    return store


def cases_text(keep: object = KEEP) -> str:
    return json.dumps({"keep": keep, "cases": [{"name": "a case", "trip_key": "k"}]})


def members_of(store: LocalStore, text: str | None = None) -> dict[str, bytes]:
    return dict(record(store, DAY, cases_text() if text is None else text))


def rows(data: bytes, folder: Path, query: str) -> list[tuple[object, ...]]:
    """The query's rows, run over the Parquet data as the table t."""
    path = folder / "read.parquet"
    path.write_bytes(data)
    with duckdb.connect() as connection:
        source = quote(str(path))
        connection.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet({source})")  # noqa: S608
        return connection.execute(query).fetchall()


def test_a_kept_run_keeps_its_pings_on_every_date_and_other_runs_are_left_out(
    bucket: LocalStore, tmp_path: Path
) -> None:
    members = members_of(bucket)

    for offset, count in ((-1, 1), (0, 4), (1, 1)):
        key = FOLDER + compacted_key(Feed.TRAIN_POSITIONS, DAY + timedelta(days=offset))
        found = rows(members[key], tmp_path, "SELECT count(*) FROM t WHERE line = 'blue'")
        assert found == [(count,)], key
    key = FOLDER + compacted_key(Feed.TRAIN_POSITIONS, DAY)
    assert rows(members[key], tmp_path, "SELECT count(*) FROM t WHERE rn = '999'") == [(0,)]


def test_a_window_keeps_only_its_lines_pings_inside_it(bucket: LocalStore, tmp_path: Path) -> None:
    members = members_of(bucket)

    key = FOLDER + compacted_key(Feed.TRAIN_POSITIONS, DAY)
    found = rows(members[key], tmp_path, "SELECT line, prdt_utc FROM t WHERE line <> 'blue'")
    assert found == [("org", LATE)]


def test_the_position_files_keep_the_kept_runs_and_windows_on_both_dates(
    bucket: LocalStore, tmp_path: Path
) -> None:
    members = members_of(bucket)

    query = "SELECT trip_route_id, vehicle_id, timestamp_utc FROM t ORDER BY ALL"
    today = FOLDER + compacted_key(Feed.GTFSRT_VEHICLE_POSITIONS, DAY)
    assert rows(members[today], tmp_path, query) == [
        ("Blue", "207", MORNING + timedelta(seconds=30)),
        ("Org", "720", LATE),
    ]
    following = FOLDER + compacted_key(Feed.GTFSRT_VEHICLE_POSITIONS, DAY + timedelta(days=1))
    assert rows(members[following], tmp_path, "SELECT vehicle_id FROM t") == [("207",)]


def test_the_train_files_keep_every_column_with_its_type(
    bucket: LocalStore, tmp_path: Path
) -> None:
    members = members_of(bucket)

    key = compacted_key(Feed.TRAIN_POSITIONS, DAY)
    describe = "SELECT column_name, column_type FROM (DESCRIBE t)"
    assert rows(members[FOLDER + key], tmp_path, describe) == rows(
        bucket.get(key), tmp_path, describe
    )


def test_the_gtfs_tables_keep_rail_routes_their_trips_and_the_stops_they_use(
    bucket: LocalStore, tmp_path: Path
) -> None:
    members = members_of(bucket)

    def ids(table: str, column: str) -> list[object]:
        query = f"SELECT {column} FROM t ORDER BY ALL"  # noqa: S608
        return [
            row[0]
            for row in rows(members[FOLDER + gtfs_table_key(VERSION, table)], tmp_path, query)
        ]

    assert ids("routes", "route_id") == ["Blue", "Org"]
    assert ids("trips", "trip_id") == ["b1"]
    assert ids("stop_times", "stop_id") == ["30011", "30021", "30031"]
    assert ids("stops", "stop_id") == ["30011", "30021", "30031", "40001", "40002", "40003"]


def test_the_service_date_map_and_cases_file_are_kept_unchanged(bucket: LocalStore) -> None:
    text = cases_text()

    members = members_of(bucket, text)

    assert members[FOLDER + SERVICE_DATES_KEY] == bucket.get(SERVICE_DATES_KEY)
    assert members[FOLDER + "cases.json"] == text.encode()
    assert all(name.startswith(FOLDER) for name in members)


def test_the_recorded_files_infer_the_kept_runs_rail_events_matched_to_their_trip(
    bucket: LocalStore, tmp_path: Path
) -> None:
    archive = zipfile.ZipFile(io.BytesIO(zip_bytes(record(bucket, DAY, cases_text()))))
    fixture = LocalStore(tmp_path / "fixture")
    for name in archive.namelist():
        fixture.put(name.removeprefix(FOLDER), archive.read(name))
    (tmp_path / "work").mkdir()

    rail = ModeWork(RailGathering(fixture), [RailEventOutput(fixture, "0.0.0")])
    inferred = DayInference(Workspace(tmp_path / "work"), [rail]).infer(DAY)

    assert inferred
    events = rows(
        fixture.get(event_key(Mode.RAIL, DAY)),
        tmp_path,
        "SELECT vehicle_label, route_id, stop_id, trip_id FROM t ORDER BY stop_sequence",
    )
    assert events == [
        ("207", "Blue", "30011", "b1"),
        ("207", "Blue", "30021", "b1"),
        ("207", "Blue", "30031", "b1"),
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not json", "is not JSON"),
        (json.dumps({"cases": []}), 'must have a "keep" object'),
        (cases_text({"runs": []}), "names no runs or windows"),
        (cases_text({"runs": [{"line": "blue"}]}), '"rn" must be text'),
        (cases_text({"runs": "blue"}), '"keep.runs" must be a list of objects'),
        (
            cases_text({"windows": [{**KEEP["windows"][0], "end": "2026-11-27T22:00:00-06:00"}]}),
            "must end after it starts",
        ),
        (
            cases_text({"windows": [{**KEEP["windows"][0], "start": "2026-11-27T23:00:00"}]}),
            "must give its offset",
        ),
    ],
)
def test_a_cases_file_that_cannot_say_what_to_keep_is_refused(
    bucket: LocalStore, text: str, message: str
) -> None:
    with pytest.raises(RecordError, match=message):
        record(bucket, DAY, text)


def test_a_date_the_service_date_map_gives_no_version_is_refused(bucket: LocalStore) -> None:
    with pytest.raises(RecordError, match="maps no GTFS version to 2026-11-29"):
        record(bucket, DAY + timedelta(days=1), cases_text())


def test_a_missing_train_file_is_refused_by_its_key(bucket: LocalStore) -> None:
    key = compacted_key(Feed.TRAIN_POSITIONS, DAY + timedelta(days=1))
    bucket.delete(key)

    with pytest.raises(RecordError, match=f"{key} is not in storage"):
        record(bucket, DAY, cases_text())


def test_a_missing_position_file_is_refused_by_its_key(bucket: LocalStore) -> None:
    key = compacted_key(Feed.GTFSRT_VEHICLE_POSITIONS, DAY + timedelta(days=1))
    bucket.delete(key)

    with pytest.raises(RecordError, match=f"{key} is not in storage"):
        record(bucket, DAY, cases_text())
