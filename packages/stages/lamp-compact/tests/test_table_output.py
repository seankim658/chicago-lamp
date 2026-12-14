import gzip
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from google.transit import gtfs_realtime_pb2
from lamp_compact.day import DayCompactor, Workspace
from lamp_compact.repeats import (
    BUS_PATTERN_REPEATS,
    BUS_ROUTE_REPEATS,
    BUS_VEHICLE_REPEATS,
    GTFSRT_TRIP_UPDATE_REPEATS,
    GTFSRT_VEHICLE_POSITION_REPEATS,
    TRAIN_POSITION_REPEATS,
    RepeatRule,
)
from lamp_compact.table_output import TableOutput
from lamp_schemas import (
    BUS_PATTERN_TABLE,
    BUS_ROUTE_TABLE,
    BUS_VEHICLE_TABLE,
    CHICAGO,
    GTFSRT_TRIP_UPDATE_TABLE,
    GTFSRT_VEHICLE_POSITION_TABLE,
    TRAIN_POSITION_TABLE,
    CompactedTable,
    Feed,
)
from lamp_storage import LocalStore

Row = dict[str, object]

DAY = date(2026, 11, 24)
JOURNAL_KEY = "coverage/journal/2026-11-24/20261125T04Z.jsonl"
BUS_KEY = "compacted/bus_vehicles/2026-11-24.parquet"
TRAIN_KEY = "compacted/train_positions/2026-11-24.parquet"
PATTERN_KEY = "compacted/bus_patterns/2026-11-24.parquet"
ROUTE_KEY = "compacted/bus_routes/2026-11-24.parquet"
VEHICLE_POSITION_KEY = "compacted/gtfsrt_vehicle_positions/2026-11-24.parquet"
TRIP_UPDATE_KEY = "compacted/gtfsrt_trip_updates/2026-11-24.parquet"
REPEATS: dict[Feed, RepeatRule] = {
    Feed.BUS_VEHICLES: BUS_VEHICLE_REPEATS,
    Feed.TRAIN_POSITIONS: TRAIN_POSITION_REPEATS,
    Feed.BUS_PATTERNS: BUS_PATTERN_REPEATS,
    Feed.BUS_ROUTES: BUS_ROUTE_REPEATS,
    Feed.GTFSRT_VEHICLE_POSITIONS: GTFSRT_VEHICLE_POSITION_REPEATS,
    Feed.GTFSRT_TRIP_UPDATES: GTFSRT_TRIP_UPDATE_REPEATS,
}
# 10:30 pm on 24 November in Chicago, and the next bus poll.
FIRST = datetime(2026, 11, 25, 4, 30, tzinfo=UTC)
SECOND = datetime(2026, 11, 25, 4, 30, 30, tzinfo=UTC)


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "bucket")


@pytest.fixture
def work_dir(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    work.mkdir()
    return work


class Day:
    """A collection date being built: raw files in the store and the journal rows naming them."""

    def __init__(self, store: LocalStore, make_row: Callable[..., Row]) -> None:
        self._store = store
        self._make_row = make_row
        self.rows: list[Row] = []

    def response(self, feed: str, poll: datetime, body: object, call: int = 0) -> str:
        return self._saved(feed, poll, json.dumps(body).encode(), call)

    def protobuf_response(self, feed: str, poll: datetime, body: bytes) -> str:
        return self._saved(feed, poll, body, 0)

    def _saved(self, feed: str, poll: datetime, body: bytes, call: int) -> str:
        stamp = poll.strftime("%Y%m%dT%H%M%SZ")
        day = poll.astimezone(CHICAGO).date().isoformat()
        extension = Feed(feed).extension
        raw_path = f"raw/{feed}/{day}/{stamp}-{call:02d}-1.{extension}.gz"
        self._store.put(raw_path, gzip.compress(body))
        self.row(feed=feed, poll_time_utc=poll.isoformat(), call_index=call, raw_path=raw_path)
        return raw_path

    def row(self, **columns: object) -> None:
        self.rows.append(self._make_row(**columns))

    def write_journal(self, make_journal: Callable[..., bytes]) -> None:
        self._store.put(JOURNAL_KEY, make_journal(*self.rows))


@pytest.fixture
def build(store: LocalStore, make_row: Callable[..., Row]) -> Day:
    return Day(store, make_row)


def buses(*vehicles: Row) -> object:
    return {"bustime-response": {"vehicle": list(vehicles)}}


def trains(*routes: object) -> object:
    return {"ctatt": {"tmst": "2026-11-24T22:30:05", "errCd": "0", "route": list(routes)}}


def patterns(*ptr: object) -> object:
    return {"bustime-response": {"ptr": list(ptr)}}


def pattern(pid: int, *seqs: int) -> Row:
    points = [{"seq": seq, "typ": "W", "lat": 41.8, "lon": -87.6, "pdist": 0.0} for seq in seqs]
    return {"pid": pid, "ln": 1000.0, "rtdir": "Eastbound", "pt": points}


def routes(*names: tuple[str, str]) -> object:
    return {"bustime-response": {"routes": [{"rt": rt, "rtnm": rtnm} for rt, rtnm in names]}}


def bus(vid: str, tmstmp: str, **fields: object) -> Row:
    return {"vid": vid, "tmstmp": tmstmp, **fields}


def train(rn: str, prdt: str) -> Row:
    return {"rn": rn, "prdt": prdt}


def vehicle_positions(poll: datetime, *vehicles: tuple[str, str, datetime]) -> bytes:
    """A GTFS-Realtime response listing each vehicle ID on its trip as of its time."""
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = int(poll.timestamp())
    for number, (vehicle_id, trip_id, time) in enumerate(vehicles):
        entity = feed.entity.add(id=str(number))
        entity.vehicle.vehicle.id = vehicle_id
        entity.vehicle.trip.trip_id = trip_id
        entity.vehicle.timestamp = int(time.timestamp())
    return feed.SerializeToString()


def compact(
    store: LocalStore,
    work_dir: Path,
    build: Day,
    make_journal: Callable[..., bytes],
    table: CompactedTable = BUS_VEHICLE_TABLE,
    poll_step: timedelta | None = None,
) -> bool:
    build.write_journal(make_journal)
    output = TableOutput(store, table, REPEATS[table.feed], poll_step=poll_step)
    return DayCompactor(store, Workspace(work_dir), [output]).compact(DAY)


def read(store: LocalStore, key: str, tmp_path: Path) -> duckdb.DuckDBPyRelation:
    path = tmp_path / "read.parquet"
    path.write_bytes(store.get(key))
    return duckdb.read_parquet(str(path))


def test_the_bus_file_has_one_row_per_ping_in_poll_order_with_its_source(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    later = build.response("bus_vehicles", SECOND, buses(bus("3", "20261124 22:30:20")))
    first = build.response(
        "bus_vehicles", FIRST, buses(bus("1", "20261124 22:29:50"), bus("2", "20261124 22:29:51"))
    )

    assert compact(store, work_dir, build, make_journal)

    file = read(store, BUS_KEY, tmp_path)
    assert file.columns == [column.name for column in BUS_VEHICLE_TABLE.columns]
    assert file.select("vid, poll_time_utc, raw_path").fetchall() == [
        ("1", FIRST, first),
        ("2", FIRST, first),
        ("3", SECOND, later),
    ]


def test_a_ping_seen_by_several_polls_is_kept_once_as_its_first_poll_saw_it(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    repeated = bus("1", "20261124 22:29:50", pdist=100)
    first = build.response("bus_vehicles", FIRST, buses(repeated))
    build.response("bus_vehicles", SECOND, buses(repeated, bus("1", "20261124 22:30:20")))

    compact(store, work_dir, build, make_journal)

    assert read(store, BUS_KEY, tmp_path).select("tmstmp, poll_time_utc, raw_path").fetchall() == [
        ("20261124 22:29:50", FIRST, first),
        ("20261124 22:30:20", SECOND, build.rows[1]["raw_path"]),
    ]


def test_the_same_time_text_an_hour_apart_when_clocks_go_back_is_two_pings(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    ping = bus("1", "20261101 01:30:15")
    build.response("bus_vehicles", datetime(2026, 11, 1, 6, 30, 30, tzinfo=UTC), buses(ping))
    build.response("bus_vehicles", datetime(2026, 11, 1, 6, 31, tzinfo=UTC), buses(ping))
    build.response("bus_vehicles", datetime(2026, 11, 1, 7, 30, 30, tzinfo=UTC), buses(ping))

    compact(store, work_dir, build, make_journal)

    rows = read(store, BUS_KEY, tmp_path).select("poll_time_utc, tmstmp, tmstmp_utc").fetchall()
    # Compared in UTC, since Python never finds a time in the repeated hour equal across zones.
    assert [
        (poll.astimezone(UTC), text, instant.astimezone(UTC)) for poll, text, instant in rows
    ] == [
        (
            datetime(2026, 11, 1, 6, 30, 30, tzinfo=UTC),
            "20261101 01:30:15",
            datetime(2026, 11, 1, 6, 30, 15, tzinfo=UTC),
        ),
        (
            datetime(2026, 11, 1, 7, 30, 30, tzinfo=UTC),
            "20261101 01:30:15",
            datetime(2026, 11, 1, 7, 30, 15, tzinfo=UTC),
        ),
    ]


def test_a_bus_ping_keeps_its_chicago_time_text_and_gains_its_utc_instant(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    build.response("bus_vehicles", FIRST, buses(bus("1", "20261124 22:29:50")))

    compact(store, work_dir, build, make_journal)

    file = read(store, BUS_KEY, tmp_path).select("tmstmp, tmstmp_utc")
    assert [str(kind) for kind in file.types] == ["VARCHAR", "TIMESTAMP WITH TIME ZONE"]
    assert file.fetchall() == [
        ("20261124 22:29:50", datetime(2026, 11, 25, 4, 29, 50, tzinfo=UTC)),
    ]


def test_a_train_ping_gains_the_utc_instant_of_its_prdt(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    red = {"@name": "red", "train": [train("901", "2026-11-24T22:29:50")]}
    build.response("train_positions", FIRST, trains(red))

    compact(store, work_dir, build, make_journal, TRAIN_POSITION_TABLE)

    assert read(store, TRAIN_KEY, tmp_path).select("prdt, prdt_utc").fetchall() == [
        ("2026-11-24T22:29:50", datetime(2026, 11, 25, 4, 29, 50, tzinfo=UTC)),
    ]


@pytest.mark.parametrize(
    ("table", "repeats"),
    [(BUS_VEHICLE_TABLE, BUS_ROUTE_REPEATS), (BUS_ROUTE_TABLE, BUS_VEHICLE_REPEATS)],
    ids=["instant without a stamp", "stamp without an instant"],
)
def test_a_table_and_repeat_rule_that_disagree_on_time_stamps_are_refused(
    store: LocalStore, table: CompactedTable, repeats: RepeatRule
) -> None:
    with pytest.raises(ValueError, match="needs a time stamp rule exactly when"):
        TableOutput(store, table, repeats)


def test_trains_are_told_apart_by_line_and_run(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    red = {"@name": "red", "train": [train("901", "2026-11-24T22:29:50")]}
    blue = {"@name": "blue", "train": train("901", "2026-11-24T22:29:50")}
    build.response("train_positions", FIRST, trains(red, blue))
    build.response("train_positions", SECOND, trains(red))

    assert compact(store, work_dir, build, make_journal, TRAIN_POSITION_TABLE)

    file = read(store, TRAIN_KEY, tmp_path)
    assert file.columns == [column.name for column in TRAIN_POSITION_TABLE.columns]
    assert file.select("line, rn, poll_time_utc, tmst").fetchall() == [
        ("red", "901", FIRST, "2026-11-24T22:30:05"),
        ("blue", "901", FIRST, "2026-11-24T22:30:05"),
    ]


def test_values_keep_their_types_and_new_fields_stay_readable(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    ping = bus("1", "20261124 22:29:50", pid=501, dly=True, lat="41.88", newField={"a": 1})
    build.response("bus_vehicles", FIRST, buses(ping))

    compact(store, work_dir, build, make_journal)

    file = read(store, BUS_KEY, tmp_path)
    [(pid, dly, lat, extra)] = file.select("pid, dly, lat, extra_fields").fetchall()
    assert (pid, dly, lat) == (501, True, "41.88")
    assert json.loads(extra) == {"newField": {"a": 1}}


def test_only_good_saved_responses_of_the_feed_are_read(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    build.response("bus_vehicles", FIRST, buses(bus("1", "20261124 22:29:50")))
    build.row(
        call_index=1, status="api_error", raw_path="raw/bus_vehicles/2026-11-24/error.json.gz"
    )
    build.row(call_index=2, status="timeout", raw_path=None)
    build.row(feed="train_positions", raw_path="raw/train_positions/2026-11-24/missing.json.gz")

    assert compact(store, work_dir, build, make_journal)

    assert read(store, BUS_KEY, tmp_path).select("vid").fetchall() == [("1",)]


def test_a_date_with_no_good_responses_writes_an_empty_file_with_every_column(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    build.row(status="timeout", raw_path=None)

    assert compact(store, work_dir, build, make_journal)

    file = read(store, BUS_KEY, tmp_path)
    assert file.columns == [column.name for column in BUS_VEHICLE_TABLE.columns]
    assert file.fetchall() == []


def test_compacting_a_date_again_writes_the_same_file(
    store: LocalStore,
    work_dir: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    build.response("bus_vehicles", FIRST, buses(bus("1", "20261124 22:29:50", newField=[1])))
    build.response("bus_vehicles", SECOND, buses(bus("2", "20261124 22:30:20")))
    compact(store, work_dir, build, make_journal)
    first = store.get(BUS_KEY)

    compact(store, work_dir, build, make_journal)

    assert store.get(BUS_KEY) == first


@pytest.mark.parametrize(
    ("spoil", "message"),
    [
        ("delete", "no object"),
        ("not gzip", "is not a whole gzip file"),
        ("wrong type", "field pdist must be integer or null, got '100'"),
    ],
)
def test_a_bad_raw_file_fails_the_feed_and_keeps_its_earlier_file(
    store: LocalStore,
    work_dir: Path,
    build: Day,
    make_journal: Callable[..., bytes],
    caplog: pytest.LogCaptureFixture,
    spoil: str,
    message: str,
) -> None:
    raw_path = build.response("bus_vehicles", FIRST, buses(bus("1", "20261124 22:29:50")))
    compact(store, work_dir, build, make_journal)
    earlier = store.get(BUS_KEY)
    if spoil == "delete":
        store.delete(raw_path)
    elif spoil == "not gzip":
        store.put(raw_path, b"{}")
    else:
        store.put(raw_path, gzip.compress(json.dumps(buses(bus("1", "x", pdist="100"))).encode()))

    assert not compact(store, work_dir, build, make_journal)

    assert store.get(BUS_KEY) == earlier
    assert message in caplog.text
    assert raw_path in caplog.text


def test_a_pattern_fetched_again_keeps_only_the_points_of_its_first_fetch(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    first = build.response("bus_patterns", FIRST, patterns(pattern(7, 1, 2)))
    build.response("bus_patterns", SECOND, patterns(pattern(7, 1, 2, 3), pattern(8, 1)))

    assert compact(store, work_dir, build, make_journal, BUS_PATTERN_TABLE)

    file = read(store, PATTERN_KEY, tmp_path)
    assert file.columns == [column.name for column in BUS_PATTERN_TABLE.columns]
    assert file.select("pid, seq, raw_path").fetchall() == [
        (7, 1, first),
        (7, 2, first),
        (8, 1, build.rows[1]["raw_path"]),
    ]


def test_a_detour_is_stored_with_its_own_points_then_its_detours(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    detour = {**pattern(9, 1, 2), "dtrid": "D-0001", "dtrpt": pattern(9, 1)["pt"]}
    build.response("bus_patterns", FIRST, patterns(pattern(7, 1), detour))

    assert compact(store, work_dir, build, make_journal, BUS_PATTERN_TABLE)

    file = read(store, PATTERN_KEY, tmp_path)
    assert file.select("pid, dtrid, point_list, seq, extra_fields").fetchall() == [
        (7, None, "pt", 1, None),
        (9, "D-0001", "pt", 1, None),
        (9, "D-0001", "pt", 2, None),
        (9, "D-0001", "dtrpt", 1, None),
    ]


def test_pattern_places_and_distances_are_stored_as_doubles(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    build.response("bus_patterns", FIRST, patterns(pattern(7, 1)))

    compact(store, work_dir, build, make_journal, BUS_PATTERN_TABLE)

    file = read(store, PATTERN_KEY, tmp_path).select("ln, lat, lon, pdist")
    assert [str(kind) for kind in file.types] == ["DOUBLE"] * 4
    assert file.fetchall() == [(1000.0, 41.8, -87.6, 0.0)]


def test_a_route_listed_by_several_polls_is_kept_once_as_first_listed(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    build.response("bus_routes", FIRST, routes(("1", "Old Name"), ("X9", "Express")))
    build.response("bus_routes", SECOND, routes(("1", "New Name"), ("2", "Added")))

    assert compact(store, work_dir, build, make_journal, BUS_ROUTE_TABLE)

    file = read(store, ROUTE_KEY, tmp_path)
    assert file.select("rt, rtnm, poll_time_utc").fetchall() == [
        ("1", "Old Name", FIRST),
        ("X9", "Express", FIRST),
        ("2", "Added", SECOND),
    ]


def test_a_vehicle_position_seen_by_several_polls_is_kept_once_as_first_seen(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    earlier = FIRST - timedelta(seconds=40)
    first = build.protobuf_response(
        "gtfsrt_vehicle_positions", FIRST, vehicle_positions(FIRST, ("1001", "T1", earlier))
    )
    later = build.protobuf_response(
        "gtfsrt_vehicle_positions",
        SECOND,
        vehicle_positions(SECOND, ("1001", "T1", earlier), ("1001", "T1", SECOND)),
    )

    assert compact(store, work_dir, build, make_journal, GTFSRT_VEHICLE_POSITION_TABLE)

    file = read(store, VEHICLE_POSITION_KEY, tmp_path)
    assert file.columns == [column.name for column in GTFSRT_VEHICLE_POSITION_TABLE.columns]
    assert file.select("vehicle_id, timestamp_utc, header_timestamp, raw_path").fetchall() == [
        ("1001", earlier, int(FIRST.timestamp()), first),
        ("1001", SECOND, int(SECOND.timestamp()), later),
    ]


def test_a_vehicle_listed_under_two_trips_at_once_keeps_both(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    body = vehicle_positions(FIRST, ("501", "T1", FIRST), ("501", "T2", FIRST))
    build.protobuf_response("gtfsrt_vehicle_positions", FIRST, body)

    compact(store, work_dir, build, make_journal, GTFSRT_VEHICLE_POSITION_TABLE)

    file = read(store, VEHICLE_POSITION_KEY, tmp_path)
    assert file.select("vehicle_id, trip_trip_id, timestamp").fetchall() == [
        ("501", "T1", int(FIRST.timestamp())),
        ("501", "T2", int(FIRST.timestamp())),
    ]


def trip_updates(poll: datetime, trip_id: str) -> bytes:
    """A GTFS-Realtime response with one trip update and a detour's shape beside it."""
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = int(poll.timestamp())
    update = feed.entity.add(id="1").trip_update
    update.trip.trip_id = trip_id
    update.timestamp = int(poll.timestamp())
    feed.entity.add(id="2").shape.shape_id = "detour-1"
    return feed.SerializeToString()


def test_every_trip_update_row_of_every_poll_is_kept(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    build.protobuf_response("gtfsrt_trip_updates", FIRST, trip_updates(FIRST, "T1"))
    build.protobuf_response("gtfsrt_trip_updates", SECOND, trip_updates(FIRST, "T1"))

    assert compact(store, work_dir, build, make_journal, GTFSRT_TRIP_UPDATE_TABLE)

    file = read(store, TRIP_UPDATE_KEY, tmp_path)
    assert file.columns == [column.name for column in GTFSRT_TRIP_UPDATE_TABLE.columns]
    assert file.select("poll_time_utc, id, trip_trip_id, timestamp_utc").fetchall() == [
        (FIRST, "1", "T1", FIRST),
        (FIRST, "2", None, None),
        (SECOND, "1", "T1", FIRST),
        (SECOND, "2", None, None),
    ]


def test_a_feed_compacted_on_a_poll_step_keeps_only_the_polls_on_that_step(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    build: Day,
    make_journal: Callable[..., bytes],
) -> None:
    off_step = FIRST + timedelta(minutes=1)
    next_step = FIRST + timedelta(minutes=15)
    for poll, trip_id in ((FIRST, "T1"), (off_step, "T2"), (next_step, "T3")):
        build.protobuf_response("gtfsrt_trip_updates", poll, trip_updates(poll, trip_id))

    step = timedelta(minutes=15)
    assert compact(store, work_dir, build, make_journal, GTFSRT_TRIP_UPDATE_TABLE, step)

    file = read(store, TRIP_UPDATE_KEY, tmp_path)
    assert file.filter("id = '1'").select("poll_time_utc, trip_trip_id").fetchall() == [
        (FIRST, "T1"),
        (next_step, "T3"),
    ]


def test_a_poll_step_of_no_time_is_refused(store: LocalStore) -> None:
    repeats = REPEATS[Feed.GTFSRT_TRIP_UPDATES]

    with pytest.raises(ValueError, match="poll step must be longer than nothing"):
        TableOutput(store, GTFSRT_TRIP_UPDATE_TABLE, repeats, poll_step=timedelta(0))
