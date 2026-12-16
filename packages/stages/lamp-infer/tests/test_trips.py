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
    minute: float,
    pdist: int | None,
    *,
    vid: str = "1001",
    tatripid: str | None = "T1",
    stsd: str | None = "2026-11-27",
    pid: int | None = 501,
    rt: str = "22",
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
        "rt": rt,
        "stst": 79200,
        "psgld": "HALF_EMPTY",
    }


def kept(connection: duckdb.DuckDBPyConnection) -> list[tuple[object, ...]]:
    # The table name is a constant, so nothing is injected.
    query = f"SELECT tatripid, vid, segment, pdist FROM {BUS_TRIP_PINGS}"  # noqa: S608
    return connection.execute(query).fetchall()


def segment_starts(connection: duckdb.DuckDBPyConnection) -> list[tuple[object, ...]]:
    """Each kept ping's segment and distance, and whether it starts a new journey."""
    # The table name is a constant, so nothing is injected.
    query = f"SELECT segment, pdist, starts_journey FROM {BUS_TRIP_PINGS}"  # noqa: S608
    return connection.execute(query).fetchall()


def counts(kept: int, behind: int = 0, without_trip: int = 0, **cuts: int) -> TripPingCounts:
    """The counts of a date whose segments split only where cuts says."""
    splits = {"route_changes": 0, "out_of_service": 0, "restarts": 0, **cuts}
    return TripPingCounts(kept=kept, behind=behind, without_trip=without_trip, **splits)


def test_a_trip_holds_its_pings_in_time_order_with_its_service_date(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(ping(2, 300), ping(0, 100), ping(1, 200))

    found = build_trip_pings(connection, DAY)

    assert found == counts(kept=3)
    query = f"SELECT service_date, tmstmp_utc, pdist, rt, stst, psgld FROM {BUS_TRIP_PINGS}"  # noqa: S608
    assert connection.execute(query).fetchall() == [
        (DAY, START, 100, "22", 79200, "HALF_EMPTY"),
        (DAY, START + timedelta(minutes=1), 200, "22", 79200, "HALF_EMPTY"),
        (DAY, START + timedelta(minutes=2), 300, "22", 79200, "HALF_EMPTY"),
    ]


def test_a_ping_keeps_its_reported_position_as_numbers(ping_connection: MakeConnection) -> None:
    connection = ping_connection({**ping(0, 100), "lat": "41.8781", "lon": "-87.6298"})

    build_trip_pings(connection, DAY)

    query = f"SELECT lat, lon FROM {BUS_TRIP_PINGS}"  # noqa: S608
    assert connection.execute(query).fetchall() == [(41.8781, -87.6298)]


def test_a_position_that_is_not_a_number_is_kept_as_none(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(
        {**ping(0, 100), "lat": "", "lon": "-87.6298"},
        {**ping(1, 200), "lat": "41.8781", "lon": "west"},
    )

    found = build_trip_pings(connection, DAY)

    assert found == counts(kept=2)
    query = f"SELECT lat, lon FROM {BUS_TRIP_PINGS}"  # noqa: S608
    assert connection.execute(query).fetchall() == [(None, -87.6298), (41.8781, None)]


def test_a_trip_past_midnight_keeps_its_pings_from_the_next_collection_date(
    ping_connection: MakeConnection,
) -> None:
    # 11:59 pm and 12:05 am in Chicago.
    connection = ping_connection(ping(119, 100), ping(125, 900))

    build_trip_pings(connection, DAY)

    assert kept(connection) == [("T1", "1001", 1, 100), ("T1", "1001", 1, 900)]


def test_trips_of_other_service_dates_are_left_out(ping_connection: MakeConnection) -> None:
    connection = ping_connection(ping(0, 100), ping(5, 100, tatripid="T2", stsd="2026-11-28"))

    found = build_trip_pings(connection, DAY)

    assert kept(connection) == [("T1", "1001", 1, 100)]
    assert found.without_trip == 0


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

    assert build_trip_pings(connection, DAY) == counts(kept=1, without_trip=1)


def test_a_ping_behind_the_furthest_point_reached_is_left_out(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(
        ping(0, 1000), ping(1, 950), ping(2, 1100), ping(3, 990), ping(4, 1200)
    )

    found = build_trip_pings(connection, DAY)

    assert [pdist for *_, pdist in kept(connection)] == [1000, 1100, 1200]
    assert found == counts(kept=3, behind=2)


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

    assert build_trip_pings(connection, DAY).behind == 0
    assert kept(connection) == [
        ("T1", "1001", 1, 5000),
        ("T1", "2002", 1, 100),
        ("T1", "2002", 1, 200),
    ]


def test_a_change_of_pattern_cuts_a_segment_without_starting_a_journey(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(ping(0, 5000), ping(1, 200, pid=502))

    build_trip_pings(connection, DAY)

    assert segment_starts(connection) == [(1, 5000, True), (2, 200, False)]


def test_a_bus_that_restarts_its_pattern_starts_a_new_journey_and_keeps_its_pings(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(ping(0, 0), ping(1, 6000), ping(30, 300), ping(31, 5000))

    found = build_trip_pings(connection, DAY)

    assert found == counts(kept=4, restarts=1)
    assert segment_starts(connection) == [
        (1, 0, True),
        (1, 6000, False),
        (2, 300, True),
        (2, 5000, False),
    ]


def test_a_fall_of_at_most_the_restart_distance_is_left_out_as_behind(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(ping(0, 3000), ping(1, 500), ping(2, 3100))

    assert build_trip_pings(connection, DAY) == counts(kept=2, behind=1)
    assert [segment for segment, *_ in segment_starts(connection)] == [1, 1]


def test_a_fall_the_next_ping_soon_undoes_is_a_gps_error_left_out_as_behind(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(ping(0, 3030), ping(0.25, 0), ping(2.25, 3162))

    assert build_trip_pings(connection, DAY) == counts(kept=2, behind=1)


def test_a_fall_undone_only_after_the_glitch_time_is_a_restart(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(ping(0, 3030), ping(1, 0), ping(3.5, 3162))

    assert build_trip_pings(connection, DAY) == counts(kept=3, restarts=1)


def test_a_wait_over_the_out_of_service_time_starts_a_new_journey(
    ping_connection: MakeConnection,
) -> None:
    connection = ping_connection(ping(0, 100), ping(30, 200), ping(61, 300))

    assert build_trip_pings(connection, DAY) == counts(kept=3, out_of_service=1)
    assert segment_starts(connection) == [(1, 100, True), (1, 200, False), (2, 300, True)]


def test_a_change_of_route_starts_a_new_journey(ping_connection: MakeConnection) -> None:
    connection = ping_connection(ping(0, 100), ping(1, 200, rt="80"))

    assert build_trip_pings(connection, DAY) == counts(kept=2, route_changes=1)
    assert segment_starts(connection) == [(1, 100, True), (2, 200, True)]


@pytest.mark.parametrize("stsd", ["20261127", "2026-11-31", "11/27/2026"])
def test_a_stsd_that_is_not_a_date_fails_the_date(
    ping_connection: MakeConnection, stsd: str
) -> None:
    connection = ping_connection(ping(0, 100), ping(1, 200, stsd=stsd))

    with pytest.raises(InvalidInputError, match=f"stsd must look like %Y-%m-%d, got '{stsd}'"):
        build_trip_pings(connection, DAY)
