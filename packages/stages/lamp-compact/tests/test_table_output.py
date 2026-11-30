import gzip
import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest
from lamp_compact.day import DayCompactor, Workspace
from lamp_compact.repeats import BUS_VEHICLE_REPEATS, TRAIN_POSITION_REPEATS
from lamp_compact.table_output import TableOutput
from lamp_schemas import BUS_VEHICLE_TABLE, CHICAGO, TRAIN_POSITION_TABLE, CompactedTable
from lamp_storage import LocalStore

Row = dict[str, object]

DAY = date(2026, 11, 24)
JOURNAL_KEY = "coverage/journal/2026-11-24/20261125T04Z.jsonl"
BUS_KEY = "compacted/bus_vehicles/2026-11-24.parquet"
TRAIN_KEY = "compacted/train_positions/2026-11-24.parquet"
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
        stamp = poll.strftime("%Y%m%dT%H%M%SZ")
        day = poll.astimezone(CHICAGO).date().isoformat()
        raw_path = f"raw/{feed}/{day}/{stamp}-{call:02d}-1.json.gz"
        self._store.put(raw_path, gzip.compress(json.dumps(body).encode()))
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


def bus(vid: str, tmstmp: str, **fields: object) -> Row:
    return {"vid": vid, "tmstmp": tmstmp, **fields}


def train(rn: str, prdt: str) -> Row:
    return {"rn": rn, "prdt": prdt}


def compact(
    store: LocalStore,
    work_dir: Path,
    build: Day,
    make_journal: Callable[..., bytes],
    table: CompactedTable = BUS_VEHICLE_TABLE,
) -> bool:
    build.write_journal(make_journal)
    repeats = BUS_VEHICLE_REPEATS if table is BUS_VEHICLE_TABLE else TRAIN_POSITION_REPEATS
    output = TableOutput(store, table, repeats)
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

    polls = read(store, BUS_KEY, tmp_path).select("poll_time_utc").fetchall()
    # Compared in UTC, since Python never finds a time in the repeated hour equal across zones.
    assert [poll.astimezone(UTC) for (poll,) in polls] == [
        datetime(2026, 11, 1, 6, 30, 30, tzinfo=UTC),
        datetime(2026, 11, 1, 7, 30, 30, tzinfo=UTC),
    ]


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
