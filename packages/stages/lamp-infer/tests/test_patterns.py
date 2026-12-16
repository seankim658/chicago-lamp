from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_infer.inputs import InputFiles, InvalidInputError
from lamp_infer.patterns import PatternCounts, find_segment_patterns
from lamp_infer.tables import BUS_PATTERN_STOPS, BUS_SEGMENT_PATTERNS
from lamp_infer.trips import build_trip_pings
from lamp_storage import LocalStore

DAY = date(2026, 11, 27)
NEXT = date(2026, 11, 28)
# 10 pm on 27 November in Chicago.
EVENING = datetime(2026, 11, 28, 4, 0, tzinfo=UTC)

Row = dict[str, object]
MakeConnection = Callable[..., duckdb.DuckDBPyConnection]
PutPatterns = Callable[..., None]


def ping(minute: int, pdist: int, *, pid: int = 501, vid: str = "1001") -> Row:
    instant = EVENING + timedelta(minutes=minute)
    trip = {"tatripid": "T1", "stsd": DAY.isoformat(), "vid": vid, "pid": pid}
    return {"poll_time_utc": instant, "tmstmp_utc": instant, "pdist": pdist, **trip}


def stop(
    pid: int, seq: int, pdist: float | None, stpid: str | None = None, **fields: object
) -> Row:
    """A stop of a pattern's own points, named after its sequence unless given."""
    stop_id = f"S{seq}" if stpid is None else stpid
    point = {"pid": pid, "point_list": "pt", "seq": seq, "typ": "S", "stpid": stop_id}
    return {**point, "stpnm": f"Stop {seq}", "pdist": pdist, **fields}


def waypoint(pid: int, seq: int, pdist: float) -> Row:
    return {"pid": pid, "point_list": "pt", "seq": seq, "typ": "W", "pdist": pdist}


def find(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, *pings: Row
) -> tuple[duckdb.DuckDBPyConnection, PatternCounts]:
    connection = ping_connection(*pings)
    build_trip_pings(connection, DAY)
    folder = tmp_path / "downloads"
    folder.mkdir(exist_ok=True)
    return connection, find_segment_patterns(connection, InputFiles(store, connection, folder))


def segments(connection: duckdb.DuckDBPyConnection) -> list[tuple[object, ...]]:
    # The table name is a constant, so nothing is injected.
    query = f"SELECT segment, pid, fetched_on, detoured FROM {BUS_SEGMENT_PATTERNS}"  # noqa: S608
    return connection.execute(query).fetchall()


def stops(connection: duckdb.DuckDBPyConnection) -> list[tuple[object, ...]]:
    # The table name is a constant, so nothing is injected.
    query = f"SELECT pid, fetched_on, seq, stpid, pdist FROM {BUS_PATTERN_STOPS}"  # noqa: S608
    return connection.execute(query).fetchall()


def test_a_segment_uses_the_definition_fetched_on_its_collection_date(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(date(2026, 11, 20), stop(501, 1, 0.0), stop(501, 2, 900.0))
    put_patterns(DAY, stop(501, 1, 0.0), stop(501, 2, 1000.0))

    connection, counts = find(ping_connection, store, tmp_path, ping(0, 100))

    assert counts == PatternCounts(
        segments=1, without_definition=0, stops_without_place=0, dates_read=1
    )
    assert segments(connection) == [(1, 501, DAY, False)]
    assert stops(connection) == [(501, DAY, 1, "S1", 0.0), (501, DAY, 2, "S2", 1000.0)]


def test_a_stop_keeps_its_position(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(501, 1, 0.0, lat=41.8781, lon=-87.6298))

    connection, _ = find(ping_connection, store, tmp_path, ping(0, 0))

    query = f"SELECT seq, lat, lon FROM {BUS_PATTERN_STOPS}"  # noqa: S608
    assert connection.execute(query).fetchall() == [(1, 41.8781, -87.6298)]


def test_a_date_without_a_definition_uses_the_latest_one_fetched_before_it(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(date(2026, 11, 20), stop(501, 1, 0.0))
    put_patterns(date(2026, 11, 25), stop(501, 1, 5.0))
    put_patterns(DAY, stop(777, 1, 0.0))
    put_patterns(NEXT, stop(501, 1, 9.0))

    connection, counts = find(ping_connection, store, tmp_path, ping(0, 100))

    assert segments(connection) == [(1, 501, date(2026, 11, 25), False)]
    assert stops(connection) == [(501, date(2026, 11, 25), 1, "S1", 5.0)]
    assert counts.dates_read == 2


def test_a_trip_past_midnight_keeps_the_definition_of_its_first_ping(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(501, 1, 0.0))
    put_patterns(NEXT, stop(501, 1, 50.0))
    # 11:50 pm, then 12:10 am in Chicago.
    pings = (ping(110, 100), ping(130, 900))

    connection, _ = find(ping_connection, store, tmp_path, *pings)

    assert segments(connection) == [(1, 501, DAY, False)]


def test_a_segment_starting_after_midnight_uses_the_next_dates_definition(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(501, 1, 0.0), stop(502, 1, 0.0))
    put_patterns(NEXT, stop(502, 1, 50.0))
    # A change of pattern at 12:10 am in Chicago starts a segment on the next date.
    pings = (ping(110, 100), ping(130, 200, pid=502))

    connection, _ = find(ping_connection, store, tmp_path, *pings)

    assert segments(connection) == [(1, 501, DAY, False), (2, 502, NEXT, False)]


def test_a_pattern_never_defined_leaves_its_segment_without_stops(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(date(2026, 11, 20), stop(777, 1, 0.0))
    put_patterns(DAY, stop(778, 1, 0.0))

    connection, counts = find(ping_connection, store, tmp_path, ping(0, 100))

    assert segments(connection) == [(1, 501, None, False)]
    assert stops(connection) == []
    assert counts == PatternCounts(
        segments=1, without_definition=1, stops_without_place=0, dates_read=2
    )


def test_a_detour_uses_its_own_stops_and_marks_its_segment(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    detour = {"dtrid": "D-0001"}
    put_patterns(
        DAY,
        stop(501, 1, 0.0, **detour),
        waypoint(501, 2, 400.0) | detour,
        stop(501, 3, 800.0, **detour),
        stop(501, 1, 0.0, stpid="D1", **detour) | {"point_list": "dtrpt"},
    )

    connection, _ = find(ping_connection, store, tmp_path, ping(0, 100))

    assert segments(connection) == [(1, 501, DAY, True)]
    assert stops(connection) == [(501, DAY, 1, "S1", 0.0), (501, DAY, 3, "S3", 800.0)]


@pytest.mark.parametrize(
    "unplaced", [{"stpid": ""}, {"pdist": None}], ids=["no stop ID", "no distance"]
)
def test_a_stop_without_an_id_or_distance_is_left_out_and_counted(
    ping_connection: MakeConnection,
    store: LocalStore,
    tmp_path: Path,
    put_patterns: PutPatterns,
    unplaced: Row,
) -> None:
    put_patterns(DAY, stop(501, 1, 0.0), stop(501, 2, 500.0) | unplaced)

    connection, counts = find(ping_connection, store, tmp_path, ping(0, 100))

    assert stops(connection) == [(501, DAY, 1, "S1", 0.0)]
    assert counts.stops_without_place == 1


def test_a_pattern_file_compacted_before_detours_were_kept_fails_the_date(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(501, 1, 0.0), drop=["point_list"])

    with pytest.raises(
        InvalidInputError, match=r"bus_patterns/2026-11-27\.parquet lacks the columns point_list"
    ):
        find(ping_connection, store, tmp_path, ping(0, 100))


def test_a_misnamed_pattern_file_fails_the_date(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path
) -> None:
    store.put("compacted/bus_patterns/latest.parquet", b"")

    with pytest.raises(InvalidInputError, match=r"latest\.parquet is not a compacted file"):
        find(ping_connection, store, tmp_path, ping(0, 100))
