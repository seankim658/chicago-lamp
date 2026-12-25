import io
import json
import zipfile
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pytest
from lamp_duck import quote
from lamp_infer.bus_day import BusGathering, GatheredBusDay
from lamp_infer.bus_events import BusEventOutput
from lamp_infer.bus_trip_coverage import BusTripCoverageOutput
from lamp_infer.day import DayInference, ModeWork, Output, Workspace
from lamp_infer.rail_day import GatheredRailDay, RailGathering
from lamp_infer.rail_events import RailEventOutput
from lamp_infer.rail_trip_coverage import RailTripCoverageOutput
from lamp_schemas import (
    BUS_PATTERN_TABLE,
    BUS_VEHICLE_TABLE,
    GTFSRT_TRIP_UPDATE_TABLE,
    GTFSRT_VEHICLE_POSITION_TABLE,
    SERVICE_DATE_COLUMNS,
    SERVICE_DATES_KEY,
    TRAIN_POSITION_TABLE,
    Feed,
    Mode,
    compacted_key,
    event_key,
    gtfs_table_key,
    trip_coverage_key,
)
from lamp_schemas.columns import Column
from lamp_storage import LocalStore
from record_inference_day import RecordError, record, zip_bytes

DAY = date(2026, 11, 28)
VERSION = "ddbf306e" + "0" * 56
FOLDER = "infer/rail/2026-11-28/"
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

# Each GTFS table's column names and rows.
Gtfs = dict[str, tuple[tuple[str, ...], list[tuple[str | None, ...]]]]


def columns_of(columns: Sequence[Column]) -> Columns:
    return [(column.name, column.type.duckdb_type) for column in columns]


TRAIN_COLUMNS = columns_of(TRAIN_POSITION_TABLE.columns)
POSITION_COLUMNS = columns_of(GTFSRT_VEHICLE_POSITION_TABLE.columns)
UPDATE_COLUMNS = columns_of(GTFSRT_TRIP_UPDATE_TABLE.columns)
SERVICE_COLUMNS = columns_of(SERVICE_DATE_COLUMNS)
STOP_TIME_COLUMNS = (
    "trip_id",
    "stop_sequence",
    "stop_id",
    "arrival_time",
    "departure_time",
    "stop_headsign",
)
GTFS: Gtfs = {
    "routes": (("route_id", "route_type"), [("Blue", "1"), ("Org", "1"), ("22", "3")]),
    "trips": (
        ("route_id", "direction_id", "direction", "trip_id", "service_id", "schd_trip_id"),
        [("Blue", "0", "South", "b1", "s", "1"), ("22", "0", "North", "x1", "s", "2")],
    ),
    "stop_times": (
        STOP_TIME_COLUMNS,
        [
            ("b1", "1", "30011", "09:00:00", "09:00:00", "Loop"),
            ("b1", "2", "30021", "09:01:00", "09:01:00", "Loop"),
            ("b1", "3", "30031", "09:02:00", "09:02:00", "Loop"),
            ("x1", "1", "1500", "09:00:00", "09:00:00", "Loop"),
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


def parquet(columns: Columns, rows: Sequence[Sequence[object]]) -> bytes:
    definition = ", ".join(f'"{name}" {kind}' for name, kind in columns)
    with TemporaryDirectory() as folder, duckdb.connect() as connection:
        path = Path(folder) / "staged.parquet"
        connection.execute("SET TimeZone = 'UTC'")
        connection.execute(f"CREATE TABLE staged ({definition})")
        if rows:
            marks = ", ".join("?" for _ in columns)
            connection.executemany(f"INSERT INTO staged VALUES ({marks})", rows)  # noqa: S608
        connection.execute(f"COPY staged TO {quote(str(path))} (FORMAT parquet)")
        return path.read_bytes()


def put_rows(store: LocalStore, key: str, columns: Columns, rows: Sequence[Ping]) -> None:
    """Store a Parquet file of the rows, with unset fields null."""
    values = [[each.get(name) for name, _ in columns] for each in rows]
    store.put(key, parquet(columns, values))


def put_gtfs(store: LocalStore, version: str, gtfs: Gtfs) -> None:
    for table, (names, values) in gtfs.items():
        columns = [(name, "VARCHAR") for name in names]
        store.put(gtfs_table_key(version, table), parquet(columns, values))


def put_trains(store: LocalStore, day: date, pings: Sequence[Ping]) -> None:
    put_rows(store, compacted_key(Feed.TRAIN_POSITIONS, day), TRAIN_COLUMNS, pings)


def put_positions(store: LocalStore, day: date, positions: Sequence[Ping]) -> None:
    put_rows(store, compacted_key(Feed.GTFSRT_VEHICLE_POSITIONS, day), POSITION_COLUMNS, positions)


def trip_update(route_id: str, trip_id: str) -> Ping:
    return {
        "id": trip_id,
        "trip_trip_id": trip_id,
        "trip_route_id": route_id,
        "trip_start_date": "20261128",
        "trip_schedule_relationship": "CANCELED",
        "timestamp_utc": MORNING,
    }


def put_updates(store: LocalStore, day: date, updates: Sequence[Ping]) -> None:
    put_rows(store, compacted_key(Feed.GTFSRT_TRIP_UPDATES, day), UPDATE_COLUMNS, updates)


def modification_mark(trip_id: str, affected_trip_id: str) -> Ping:
    """A CANCELED mark of a detour, naming the trip it affects rather than its own."""
    return {
        **trip_update("", trip_id),
        "trip_route_id": None,
        "trip_modified_trip_modifications_id": "detour",
        "trip_modified_trip_affected_trip_id": affected_trip_id,
    }


# The rail trip b1's own mark and a detour's mark of it, beside marks of a bus trip.
RAIL_UPDATES = [
    trip_update("Blue", "b1"),
    modification_mark("m1", "b1"),
    trip_update("22", "x1"),
    modification_mark("m2", "x1"),
]


@pytest.fixture
def bucket(tmp_path: Path) -> LocalStore:
    """A store holding everything rail inference reads for DAY, and trains to leave out."""
    store = LocalStore(tmp_path / "bucket")
    put_trains(store, DAY - timedelta(days=1), [ping("blue", "207", LATE)])
    pings = [
        *trip("blue", "207", MORNING),
        *trip("blue", "999", MORNING),
        ping("org", "720", LATE),
        ping("org", "720", MORNING),
        ping("red", "830", LATE),
    ]
    put_trains(store, DAY, pings)
    tomorrow = MORNING + timedelta(days=1)
    put_trains(store, DAY + timedelta(days=1), [ping("blue", "207", tomorrow)])
    positions = [
        position("Blue", "207", MORNING + timedelta(seconds=30)),
        position("Blue", "999", MORNING + timedelta(seconds=30)),
        position("Org", "720", LATE),
        position("Org", "720", MORNING),
    ]
    put_positions(store, DAY, positions)
    put_positions(store, DAY + timedelta(days=1), [position("Blue", "207", tomorrow)])
    for collection_date in (DAY, DAY + timedelta(days=1)):
        put_updates(store, collection_date, RAIL_UPDATES)
    services = [(DAY, VERSION, ["s"])]
    store.put(SERVICE_DATES_KEY, parquet(SERVICE_COLUMNS, services))
    put_gtfs(store, VERSION, GTFS)
    return store


def cases_text(keep: object = KEEP) -> str:
    return json.dumps({"keep": keep, "cases": [{"name": "a case", "trip_key": "k"}]})


def members_of(store: LocalStore, text: str | None = None) -> dict[str, bytes]:
    return dict(record(store, Mode.RAIL, DAY, cases_text() if text is None else text))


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


def test_the_gtfs_tables_of_the_dates_either_side_are_kept_too(bucket: LocalStore) -> None:
    before, after = "e" * 64, "f" * 64
    dates = [(DAY - timedelta(days=1), before), (DAY, VERSION), (DAY + timedelta(days=1), after)]
    services = [(day, version, ["s"]) for day, version in dates]
    bucket.put(SERVICE_DATES_KEY, parquet(SERVICE_COLUMNS, services))
    for version in (before, after):
        put_gtfs(bucket, version, GTFS)

    names = members_of(bucket)

    for version in (before, VERSION, after):
        assert f"{FOLDER}{gtfs_table_key(version, 'stop_times')}" in names


def test_the_trip_updates_keep_the_marks_of_rail_trips_on_both_dates(
    bucket: LocalStore, tmp_path: Path
) -> None:
    members = members_of(bucket)

    for collection_date in (DAY, DAY + timedelta(days=1)):
        key = FOLDER + compacted_key(Feed.GTFSRT_TRIP_UPDATES, collection_date)
        found = rows(members[key], tmp_path, "SELECT trip_trip_id FROM t ORDER BY ALL")
        assert found == [("b1",), ("m1",)], key


def test_the_service_date_map_and_cases_file_are_kept_unchanged(bucket: LocalStore) -> None:
    text = cases_text()

    members = members_of(bucket, text)

    assert members[FOLDER + SERVICE_DATES_KEY] == bucket.get(SERVICE_DATES_KEY)
    assert members[FOLDER + "cases.json"] == text.encode()
    assert all(name.startswith(FOLDER) for name in members)


def test_the_recorded_files_infer_the_kept_runs_rail_events_and_trip_coverage(
    bucket: LocalStore, tmp_path: Path
) -> None:
    archive = zipfile.ZipFile(io.BytesIO(zip_bytes(record(bucket, Mode.RAIL, DAY, cases_text()))))
    fixture = LocalStore(tmp_path / "fixture")
    for name in archive.namelist():
        fixture.put(name.removeprefix(FOLDER), archive.read(name))
    (tmp_path / "work").mkdir()
    outputs: list[Output[GatheredRailDay]] = [
        RailEventOutput(fixture, "0.0.0"),
        RailTripCoverageOutput(fixture, "0.0.0"),
    ]

    rail = ModeWork(RailGathering(fixture), outputs)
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
    # b1 has times at fewer stations than seeing a trip takes, and its marks cancel it.
    coverage = rows(
        fixture.get(trip_coverage_key(Mode.RAIL, DAY)),
        tmp_path,
        "SELECT route_id, sum(scheduled_trips), sum(seen_trips), sum(cancelled_trips) "
        "FROM t GROUP BY route_id",
    )
    assert coverage == [("Blue", 1, 0, 1)]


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
        record(bucket, Mode.RAIL, DAY, text)


def test_a_date_the_service_date_map_gives_no_version_is_refused(bucket: LocalStore) -> None:
    with pytest.raises(RecordError, match="maps no GTFS version to 2026-11-29"):
        record(bucket, Mode.RAIL, DAY + timedelta(days=1), cases_text())


def test_a_missing_train_file_is_refused_by_its_key(bucket: LocalStore) -> None:
    key = compacted_key(Feed.TRAIN_POSITIONS, DAY + timedelta(days=1))
    bucket.delete(key)

    with pytest.raises(RecordError, match=f"{key} is not in storage"):
        record(bucket, Mode.RAIL, DAY, cases_text())


@pytest.mark.parametrize("feed", [Feed.GTFSRT_VEHICLE_POSITIONS, Feed.GTFSRT_TRIP_UPDATES])
def test_a_missing_gtfs_realtime_file_is_refused_by_its_key(bucket: LocalStore, feed: Feed) -> None:
    key = compacted_key(feed, DAY + timedelta(days=1))
    bucket.delete(key)

    with pytest.raises(RecordError, match=f"{key} is not in storage"):
        record(bucket, Mode.RAIL, DAY, cases_text())


# Bus recordings.

BUS_FOLDER = "infer/bus/2026-11-28/"
NEXT_VERSION = "f" * 64
TOMORROW = DAY + timedelta(days=1)
BUS_STOPS = 6
STOP_FEET = 1000


def bus_trip(vid: str, rt: str, pid: int, start: datetime, day: date = DAY) -> list[Ping]:
    """A bus of the service date seen at each stop of its pattern in turn, a minute apart."""
    trip = {"vid": vid, "rt": rt, "pid": pid, "tatripid": f"T{vid}", "stsd": day.isoformat()}
    pings = []
    for index in range(BUS_STOPS):
        instant = start + timedelta(minutes=index)
        pings.append(
            {"poll_time_utc": instant, "tmstmp_utc": instant, "pdist": index * STOP_FEET, **trip}
        )
    return pings


def pattern(pid: int, stop_prefix: str) -> list[Ping]:
    point = {"pid": pid, "rtdir": "Northbound", "point_list": "pt", "typ": "S"}
    return [
        {**point, "seq": seq, "stpid": f"{stop_prefix}{seq}", "pdist": float((seq - 1) * STOP_FEET)}
        for seq in range(1, BUS_STOPS + 1)
    ]


def bus_position(vid: str, trip_id: str, instant: datetime) -> Ping:
    return {
        "vehicle_id": vid,
        "trip_trip_id": trip_id,
        "trip_route_id": "22" if vid == "8001" else "9",
        "trip_start_date": "20261128",
        "trip_start_time": "09:00:00",
        "timestamp_utc": instant,
    }


def stop_rows(*stop_ids: str) -> list[tuple[str | None, ...]]:
    """Bus stops, each without a parent station."""
    return [(stop_id, None) for stop_id in stop_ids]


def stop_times(trip_id: str, stop_prefix: str, stops: int) -> list[tuple[str, ...]]:
    return [
        (trip_id, str(seq), f"{stop_prefix}{seq}", f"09:0{seq - 1}:00", f"09:0{seq - 1}:00", "Loop")
        for seq in range(1, stops + 1)
    ]


# Route 22's trip N1 stops at S1 to S5, and its pattern also at S6. Route 9
# belongs to the bus left out.
BUS_GTFS: Gtfs = {
    "routes": (("route_id", "route_type"), [("22", "3"), ("9", "3"), ("Red", "1")]),
    "trips": (
        ("route_id", "direction_id", "direction", "trip_id", "service_id", "schd_trip_id"),
        [
            ("22", "0", "North", "N1", "wk", "1"),
            ("22", "0", "North", "N2", "wk", "2"),
            ("9", "0", "North", "X1", "wk", "3"),
        ],
    ),
    "stop_times": (
        STOP_TIME_COLUMNS,
        [*stop_times("N1", "S", 5), *stop_times("N2", "S", 1), *stop_times("X1", "P", 6)],
    ),
    "stops": (
        ("stop_id", "parent_station"),
        stop_rows(*(f"{prefix}{seq}" for prefix in "SP" for seq in range(1, BUS_STOPS + 1))),
    ),
}
# The next date's version has route 22's trip after midnight.
NEXT_GTFS: Gtfs = {
    "routes": (("route_id", "route_type"), [("22", "3"), ("9", "3")]),
    "trips": (
        ("route_id", "direction_id", "direction", "trip_id", "service_id", "schd_trip_id"),
        [("22", "0", "North", "M1", "sat", "4"), ("9", "0", "North", "Y1", "sat", "5")],
    ),
    "stop_times": (
        STOP_TIME_COLUMNS,
        [
            ("M1", "1", "S1", "00:30:00", "00:30:00", "Loop"),
            ("Y1", "1", "P1", "00:30:00", "00:30:00", "Loop"),
        ],
    ),
    "stops": (("stop_id", "parent_station"), stop_rows("S1", "P1")),
}


BUS_COLUMNS = columns_of(BUS_VEHICLE_TABLE.columns)
PATTERN_COLUMNS = columns_of(BUS_PATTERN_TABLE.columns)


@pytest.fixture
def bus_bucket(tmp_path: Path) -> LocalStore:
    """A store holding everything bus inference reads for DAY, and a bus to leave out."""
    store = LocalStore(tmp_path / "bus_bucket")
    today = [*bus_trip("8001", "22", 501, MORNING), *bus_trip("8002", "9", 601, MORNING)]
    later = MORNING + timedelta(days=1)
    tomorrow = [
        *bus_trip("8001", "22", 501, later, TOMORROW),
        *bus_trip("8002", "9", 601, later, TOMORROW),
    ]
    put_rows(store, compacted_key(Feed.BUS_VEHICLES, DAY), BUS_COLUMNS, today)
    put_rows(store, compacted_key(Feed.BUS_VEHICLES, TOMORROW), BUS_COLUMNS, tomorrow)
    points = [*pattern(501, "S"), *pattern(601, "P")]
    updates = [trip_update("22", "N2"), trip_update("9", "X1")]
    for collection_date in (DAY, TOMORROW):
        put_rows(store, compacted_key(Feed.BUS_PATTERNS, collection_date), PATTERN_COLUMNS, points)
        key = compacted_key(Feed.GTFSRT_TRIP_UPDATES, collection_date)
        put_rows(store, key, UPDATE_COLUMNS, updates)
    positions = [
        bus_position("8001", "N1", MORNING + timedelta(minutes=1)),
        bus_position("8001", "N1", MORNING + timedelta(minutes=3)),
        bus_position("8002", "X1", MORNING + timedelta(minutes=1)),
    ]
    put_positions(store, DAY, positions)
    put_positions(store, TOMORROW, [])
    services = [(DAY, VERSION, ["wk"]), (TOMORROW, NEXT_VERSION, ["sat"])]
    store.put(SERVICE_DATES_KEY, parquet(SERVICE_COLUMNS, services))
    put_gtfs(store, VERSION, BUS_GTFS)
    put_gtfs(store, NEXT_VERSION, NEXT_GTFS)
    return store


def bus_cases(buses: object = ("8001",)) -> str:
    keep = {"buses": list(buses) if isinstance(buses, tuple) else buses}
    return json.dumps({"keep": keep, "cases": [{"name": "a case", "vid": "8001"}]})


def bus_members(store: LocalStore, text: str | None = None) -> dict[str, bytes]:
    return dict(record(store, Mode.BUS, DAY, bus_cases() if text is None else text))


def test_a_kept_bus_keeps_its_pings_on_both_dates_and_other_buses_are_left_out(
    bus_bucket: LocalStore, tmp_path: Path
) -> None:
    members = bus_members(bus_bucket)

    for collection_date in (DAY, TOMORROW):
        key = BUS_FOLDER + compacted_key(Feed.BUS_VEHICLES, collection_date)
        found = rows(members[key], tmp_path, "SELECT vid, count(*) FROM t GROUP BY vid")
        assert found == [("8001", BUS_STOPS)], key


def test_the_pattern_files_keep_the_patterns_the_kept_buses_ran(
    bus_bucket: LocalStore, tmp_path: Path
) -> None:
    members = bus_members(bus_bucket)

    for collection_date in (DAY, TOMORROW):
        key = BUS_FOLDER + compacted_key(Feed.BUS_PATTERNS, collection_date)
        found = rows(members[key], tmp_path, "SELECT pid, count(*) FROM t GROUP BY pid")
        assert found == [(501, BUS_STOPS)], key


def test_positions_keep_the_kept_buses_and_trip_updates_their_routes(
    bus_bucket: LocalStore, tmp_path: Path
) -> None:
    members = bus_members(bus_bucket)

    positions = BUS_FOLDER + compacted_key(Feed.GTFSRT_VEHICLE_POSITIONS, DAY)
    found = rows(members[positions], tmp_path, "SELECT DISTINCT vehicle_id FROM t")
    assert found == [("8001",)]
    for collection_date in (DAY, TOMORROW):
        updates = BUS_FOLDER + compacted_key(Feed.GTFSRT_TRIP_UPDATES, collection_date)
        found = rows(members[updates], tmp_path, "SELECT trip_route_id, trip_trip_id FROM t")
        assert found == [("22", "N2")], updates


def test_the_gtfs_tables_of_both_dates_keep_the_kept_routes_and_their_pattern_stops(
    bus_bucket: LocalStore, tmp_path: Path
) -> None:
    members = bus_members(bus_bucket)

    def ids(version: str, table: str, column: str) -> list[object]:
        query = f"SELECT DISTINCT {column} FROM t ORDER BY ALL"  # noqa: S608
        key = BUS_FOLDER + gtfs_table_key(version, table)
        return [row[0] for row in rows(members[key], tmp_path, query)]

    assert ids(VERSION, "routes", "route_id") == ["22"]
    assert ids(VERSION, "trips", "trip_id") == ["N1", "N2"]
    assert ids(VERSION, "stop_times", "trip_id") == ["N1", "N2"]
    # S6 is on the kept bus's pattern, though no trip of route 22 stops there.
    assert ids(VERSION, "stops", "stop_id") == [f"S{seq}" for seq in range(1, BUS_STOPS + 1)]
    assert ids(NEXT_VERSION, "trips", "trip_id") == ["M1"]


def test_the_recorded_files_infer_the_kept_bus_matched_to_its_trip_and_its_coverage(
    bus_bucket: LocalStore, tmp_path: Path
) -> None:
    archive = zipfile.ZipFile(io.BytesIO(zip_bytes(record(bus_bucket, Mode.BUS, DAY, bus_cases()))))
    fixture = LocalStore(tmp_path / "fixture")
    for name in archive.namelist():
        fixture.put(name.removeprefix(BUS_FOLDER), archive.read(name))
    (tmp_path / "work").mkdir()
    outputs: list[Output[GatheredBusDay]] = [
        BusEventOutput(fixture, "0.0.0"),
        BusTripCoverageOutput(fixture, "0.0.0"),
    ]

    inferred = DayInference(
        Workspace(tmp_path / "work"), [ModeWork(BusGathering(fixture), outputs)]
    ).infer(DAY)

    assert inferred
    events = rows(
        fixture.get(event_key(Mode.BUS, DAY)),
        tmp_path,
        "SELECT DISTINCT vehicle_label, route_id, trip_id FROM t",
    )
    assert events == [("8001", "22", "N1")]
    assert fixture.exists(trip_coverage_key(Mode.BUS, DAY))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (json.dumps({"keep": {}}), '"keep.buses" must be a list of bus numbers'),
        (bus_cases([]), '"keep.buses" must be a list of bus numbers'),
        (bus_cases([8001]), "a bus number must be text"),
        (bus_cases(("8001", "8003", "7000")), "no pings of buses 7000, 8003"),
    ],
)
def test_a_bus_cases_file_that_cannot_say_what_to_keep_is_refused(
    bus_bucket: LocalStore, text: str, message: str
) -> None:
    with pytest.raises(RecordError, match=message):
        record(bus_bucket, Mode.BUS, DAY, text)


def test_a_kept_pattern_neither_pattern_file_has_is_refused(bus_bucket: LocalStore) -> None:
    for collection_date in (DAY, TOMORROW):
        key = compacted_key(Feed.BUS_PATTERNS, collection_date)
        put_rows(bus_bucket, key, PATTERN_COLUMNS, pattern(601, "P"))

    with pytest.raises(RecordError, match="the pattern files have no patterns 501"):
        record(bus_bucket, Mode.BUS, DAY, bus_cases())


def test_a_missing_trip_update_file_is_refused_by_its_key(bus_bucket: LocalStore) -> None:
    key = compacted_key(Feed.GTFSRT_TRIP_UPDATES, TOMORROW)
    bus_bucket.delete(key)

    with pytest.raises(RecordError, match=f"{key} is not in storage"):
        record(bus_bucket, Mode.BUS, DAY, bus_cases())
