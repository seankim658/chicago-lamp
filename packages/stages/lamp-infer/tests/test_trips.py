from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import duckdb
import pytest
from lamp_infer.inputs import InvalidInputError
from lamp_infer.tables import BUS_TRIP_PINGS
from lamp_infer.trips import TripPingCounts, build_trip_pings

DAY = date(2026, 11, 27)
# 10 pm on 27 November in Chicago.
START = datetime(2026, 11, 28, 4, 0, tzinfo=UTC)

Ping = dict[str, object]
MakeConnection = Callable[..., duckdb.DuckDBPyConnection]


def ping(
    minute: int,
    pdist: int | None,
    *,
    vid: str = "1001",
    tatripid: str | None = "T1",
    stsd: str | None = "2026-11-27",
    pid: int | None = 501,
    poll_delay: int = 10,
) -> Ping:
    instant = START + timedelta(minutes=minute)
    return {
        "poll_time_utc": instant + timedelta(seconds=poll_delay),
        "raw_path": f"raw/bus_vehicles/{minute}-{poll_delay}.json.gz",
        "vid": vid,
        "tmstmp_utc": instant,
        "tatripid": tatripid,
        "stsd": stsd,
        "pid": pid,
        "pdist": pdist,
        "rt": "22",
        "stst": 79200,
        "psgld": "HALF_EMPTY",
    }


def kept(connection: duckdb.DuckDBPyConnection) -> list[tuple[object, ...]]:
    # The table name is a constant, so nothing is injected.
    query = f"SELECT tatripid, vid, segment, pdist FROM {BUS_TRIP_PINGS}"  # noqa: S608
    return connection.execute(query).fetchall()


def test_a_trip_holds_its_pings_in_time_order_with_its_service_date(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(ping(2, 300), ping(0, 100), ping(1, 200))

    counts = build_trip_pings(connection, DAY)

    assert counts == TripPingCounts(kept=3, behind=0, without_trip=0)
    query = f"SELECT service_date, tmstmp_utc, pdist, rt, stst, psgld FROM {BUS_TRIP_PINGS}"  # noqa: S608
    assert connection.execute(query).fetchall() == [
        (DAY, START, 100, "22", 79200, "HALF_EMPTY"),
        (DAY, START + timedelta(minutes=1), 200, "22", 79200, "HALF_EMPTY"),
        (DAY, START + timedelta(minutes=2), 300, "22", 79200, "HALF_EMPTY"),
    ]


def test_a_trip_past_midnight_keeps_its_pings_from_the_next_collection_date(
    ping_connection: MakeConnection,
) -> None:
    # 11:59 pm and 12:05 am in Chicago.
    connection = ping_connection(ping(119, 100), ping(125, 900))

    build_trip_pings(connection, DAY)

    assert kept(connection) == [("T1", "1001", 1, 100), ("T1", "1001", 1, 900)]


def test_trips_of_other_service_dates_are_left_out(ping_connection: MakeConnection) -> None:
    connection = ping_connection(ping(0, 100), ping(5, 100, tatripid="T2", stsd="2026-11-28"))

    counts = build_trip_pings(connection, DAY)

    assert kept(connection) == [("T1", "1001", 1, 100)]
    assert counts.without_trip == 0


def test_a_ping_polled_in_both_collection_dates_is_kept_once(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(ping(0, 100, poll_delay=10), ping(0, 100, poll_delay=40))

    assert build_trip_pings(connection, DAY).kept == 1


@pytest.mark.parametrize(
    "missing",
    [{"tatripid": None}, {"tatripid": ""}, {"stsd": None}, {"pid": None}, {"pdist": None}],
    ids=["no tatripid", "empty tatripid", "no stsd", "no pid", "no pdist"],
)
def test_a_ping_without_a_trip_pattern_or_distance_is_left_out_and_counted(
    ping_connection: MakeConnection, missing: dict[str, object]
) -> None:
    lacking = {**ping(1, 200), **missing}
    connection = ping_connection(ping(0, 100), lacking)

    counts = build_trip_pings(connection, DAY)

    assert counts == TripPingCounts(kept=1, behind=0, without_trip=1)


def test_a_ping_behind_the_furthest_point_reached_is_left_out(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(
        ping(0, 1000), ping(1, 950), ping(2, 1100), ping(3, 990), ping(4, 1200)
    )

    counts = build_trip_pings(connection, DAY)

    assert [pdist for *_, pdist in kept(connection)] == [1000, 1100, 1200]
    assert counts == TripPingCounts(kept=3, behind=2, without_trip=0)


def test_a_bus_standing_still_keeps_every_ping(ping_connection: MakeConnection) -> None:
    connection = ping_connection(ping(0, 500), ping(1, 500), ping(2, 500))

    assert build_trip_pings(connection, DAY).kept == 3


def test_a_trip_that_changes_pattern_starts_a_new_segment_measured_from_its_start(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(
        ping(0, 5000), ping(1, 6000), ping(2, 200, pid=502), ping(3, 400, pid=502)
    )

    build_trip_pings(connection, DAY)

    assert kept(connection) == [
        ("T1", "1001", 1, 5000),
        ("T1", "1001", 1, 6000),
        ("T1", "1001", 2, 200),
        ("T1", "1001", 2, 400),
    ]


def test_two_buses_on_the_same_trip_number_are_two_trips(ping_connection: MakeConnection) -> None:
    connection = ping_connection(ping(0, 5000), ping(1, 100, vid="2002"), ping(2, 200, vid="2002"))

    counts = build_trip_pings(connection, DAY)

    assert counts.behind == 0
    assert kept(connection) == [
        ("T1", "1001", 1, 5000),
        ("T1", "2002", 1, 100),
        ("T1", "2002", 1, 200),
    ]


@pytest.mark.parametrize("stsd", ["20261127", "2026-11-31", "11/27/2026"])
def test_a_stsd_that_is_not_a_date_fails_the_date(
    ping_connection: MakeConnection, stsd: str
) -> None:
    connection = ping_connection(ping(0, 100), ping(1, 200, stsd=stsd))

    with pytest.raises(InvalidInputError, match=f"stsd must look like %Y-%m-%d, got '{stsd}'"):
        build_trip_pings(connection, DAY)
