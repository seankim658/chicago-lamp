from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_infer.crossings import CrossingCounts, build_stop_crossings
from lamp_infer.inputs import InputFiles
from lamp_infer.patterns import find_segment_patterns
from lamp_infer.tables import BUS_STOP_CROSSINGS
from lamp_infer.trips import build_trip_pings
from lamp_storage import LocalStore

DAY = date(2026, 11, 27)
# 10 pm on 27 November in Chicago.
START = datetime(2026, 11, 28, 4, 0, tzinfo=UTC)

Row = dict[str, object]
MakeConnection = Callable[..., duckdb.DuckDBPyConnection]
PutPatterns = Callable[..., None]
Crossing = tuple[object, ...]

# Every ping and stop here stands at the same spot, so distance along the
# pattern alone decides which stop a ping is at.
PING_PLACE = {"lat": "41.8781", "lon": "-87.6298"}
STOP_PLACE = {"lat": 41.8781, "lon": -87.6298}
# A degree of latitude on a sphere the earth's mean size.
FEET_PER_DEGREE_OF_LATITUDE = 364_812


def ping(seconds: int, pdist: int, pid: int = 501) -> Row:
    instant = START + timedelta(seconds=seconds)
    trip = {"tatripid": "T1", "stsd": DAY.isoformat(), "vid": "1001", "pid": pid}
    return {"poll_time_utc": instant, "tmstmp_utc": instant, "pdist": pdist, **trip, **PING_PLACE}


def stop(seq: int, pdist: float, pid: int = 501, **fields: object) -> Row:
    point = {"pid": pid, "point_list": "pt", "seq": seq, "typ": "S", "stpid": f"S{seq}"}
    return {**point, "pdist": pdist, **STOP_PLACE, **fields}


def moved_north(row: Row, feet: float) -> Row:
    """The ping, reported the given distance north of where every stop stands."""
    return {**row, "lat": str(float(STOP_PLACE["lat"]) + feet / FEET_PER_DEGREE_OF_LATITUDE)}


def at(seconds: int) -> datetime:
    return START + timedelta(seconds=seconds)


@pytest.fixture
def cross(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> Callable[..., tuple[list[Crossing], CrossingCounts]]:
    """Cross the stops with the pings, and return each crossing's stop, times and methods."""

    def run(stops: list[Row], *pings: Row) -> tuple[list[Crossing], CrossingCounts]:
        put_patterns(DAY, *stops)
        connection = ping_connection(*pings)
        build_trip_pings(connection, DAY)
        folder = tmp_path / "downloads"
        folder.mkdir(exist_ok=True)
        find_segment_patterns(connection, InputFiles(store, connection, folder))
        counts = build_stop_crossings(connection)
        query = (
            "SELECT stpid, arrival_dt, arrival_method, departure_dt, departure_method, "  # noqa: S608
            f"dwell_time_seconds FROM {BUS_STOP_CROSSINGS}"
        )
        return connection.execute(query).fetchall(), counts

    return run


Cross = Callable[..., tuple[list[Crossing], CrossingCounts]]


def test_a_stop_between_two_pings_is_crossed_in_proportion_to_distance(cross: Cross) -> None:
    crossings, counts = cross([stop(1, 250.0)], ping(0, 0), ping(60, 1000))

    assert crossings == [("S1", at(15), "interpolated", at(15), "interpolated", None)]
    assert counts == CrossingCounts(
        stops=1,
        observed=0,
        interpolated=1,
        too_far_apart=0,
        too_fast=0,
        unbracketed=0,
        away_from_stop=0,
    )


def test_an_interpolated_time_is_rounded_to_the_whole_second(cross: Cross) -> None:
    # A third of the way through a minute is 20 seconds, at 19.98.
    crossings, _ = cross([stop(1, 333.0)], ping(0, 0), ping(60, 1000))

    assert crossings[0][1] == at(20)


def test_two_pings_within_the_stop_radius_are_seen_arriving_and_leaving(cross: Cross) -> None:
    pings = (ping(0, 1000), ping(60, 1050), ping(120, 1080), ping(180, 2000))

    crossings, counts = cross([stop(1, 1040.0)], *pings)

    assert crossings == [("S1", at(0), "observed", at(120), "observed", 120)]
    assert counts.observed == 1


def test_one_ping_within_the_stop_radius_is_not_enough_to_see_the_bus_there(
    cross: Cross,
) -> None:
    crossings, _ = cross([stop(1, 1000.0)], ping(0, 0), ping(60, 950), ping(120, 2000))

    # 50 of the 1050 feet between the pings, in a minute, is 2.86 seconds.
    assert crossings == [("S1", at(63), "interpolated", at(63), "interpolated", None)]


def test_a_bus_standing_at_a_stop_is_seen_there_for_as_long_as_it_stood(cross: Cross) -> None:
    crossings, _ = cross([stop(1, 520.0)], ping(0, 500), ping(60, 500), ping(120, 800))

    assert crossings == [("S1", at(0), "observed", at(60), "observed", 60)]


def test_a_bus_off_its_route_at_the_first_stops_distance_is_not_seen_there(
    cross: Cross,
) -> None:
    # Bus Tracker reports a distance of 0 for a bus that hasn't joined its
    # pattern, wherever it is, here 2 miles away.
    away = 10_560
    stops = [stop(1, 0.0), stop(2, 3000.0)]
    pings = [moved_north(ping(0, 0), away), moved_north(ping(30, 0), away)]

    crossings, counts = cross(stops, *pings, ping(60, 2800), ping(90, 3200))

    assert crossings[0] == ("S1", None, None, None, None, None)
    assert crossings[1][2] == "interpolated"
    assert counts.observed == 0
    assert counts.away_from_stop == 2


def test_a_bus_laying_over_a_little_way_from_its_stop_is_seen_there(cross: Cross) -> None:
    pings = [moved_north(ping(0, 0), 250), moved_north(ping(300, 0), 250)]

    crossings, counts = cross([stop(1, 0.0)], *pings, ping(330, 200))

    assert crossings == [("S1", at(0), "observed", at(300), "observed", 300)]
    assert counts.away_from_stop == 0


def test_a_ping_further_from_its_stop_than_a_bus_lays_over_is_not_there(cross: Cross) -> None:
    pings = [moved_north(ping(0, 0), 350), moved_north(ping(300, 0), 350)]

    crossings, counts = cross([stop(1, 0.0)], *pings, ping(330, 200))

    assert crossings == [("S1", None, None, None, None, None)]
    assert counts.away_from_stop == 2


def test_a_ping_with_no_position_is_at_no_stop(cross: Cross) -> None:
    pings = [{**ping(0, 0), "lat": ""}, {**ping(60, 0), "lon": None}]

    crossings, counts = cross([stop(1, 0.0)], *pings, ping(90, 200))

    assert crossings == [("S1", None, None, None, None, None)]
    assert counts.away_from_stop == 2


def test_no_ping_is_at_a_stop_with_no_position(cross: Cross) -> None:
    crossings, counts = cross([stop(1, 0.0, lat=None)], ping(0, 0), ping(60, 0), ping(90, 200))

    assert crossings == [("S1", None, None, None, None, None)]
    assert counts.away_from_stop == 2


def test_a_ping_within_the_radius_of_two_stops_counts_toward_the_nearer_one(
    cross: Cross,
) -> None:
    # The stops are 150 feet apart, so the pings at 1060, 1080 and 1100 are
    # within 100 feet of both. Counted toward both, the first stop's departure
    # would come after the second stop's arrival.
    pings = (ping(0, 950), ping(60, 1060), ping(120, 1080), ping(180, 1100), ping(240, 1400))

    crossings, _ = cross([stop(1, 1000.0), stop(2, 1150.0)], *pings)

    assert crossings == [
        ("S1", at(0), "observed", at(60), "observed", 60),
        ("S2", at(120), "observed", at(180), "observed", 60),
    ]


def test_a_ping_halfway_between_two_stops_counts_toward_the_earlier_one(cross: Cross) -> None:
    pings = (ping(0, 960), ping(60, 1050), ping(120, 1120), ping(180, 1400))

    crossings, _ = cross([stop(1, 1000.0), stop(2, 1100.0)], *pings)

    # S2 keeps one ping, so it is crossed 50 of the 70 feet into the minute
    # from 1050 to 1120, at 42.86 seconds.
    assert crossings == [
        ("S1", at(0), "observed", at(60), "observed", 60),
        ("S2", at(103), "interpolated", at(103), "interpolated", None),
    ]


def test_a_ping_nearer_a_stop_the_trip_did_not_pass_does_not_count_toward_the_next(
    cross: Cross,
) -> None:
    pings = (ping(0, 50), ping(60, 60), ping(120, 110), ping(180, 400))

    crossings, _ = cross([stop(1, 0.0), stop(2, 120.0)], *pings)

    # 10 of the 290 feet from 110 to 400, in a minute, is 2.07 seconds.
    assert crossings == [("S2", at(122), "interpolated", at(122), "interpolated", None)]


def test_a_stop_after_a_bus_stood_still_is_crossed_from_its_last_standing_ping(
    cross: Cross,
) -> None:
    crossings, _ = cross([stop(1, 650.0)], ping(0, 500), ping(60, 500), ping(120, 800))

    assert crossings[0][1] == at(90)


def test_pings_exactly_the_gap_limit_apart_still_place_a_crossing(cross: Cross) -> None:
    crossings, _ = cross([stop(1, 500.0)], ping(0, 0), ping(120, 1000))

    assert crossings[0][1:3] == (at(60), "interpolated")


def test_pings_further_apart_than_the_gap_limit_leave_the_stop_without_times(
    cross: Cross,
) -> None:
    crossings, counts = cross([stop(1, 500.0)], ping(0, 0), ping(121, 1000))

    assert crossings == [("S1", None, None, None, None, None)]
    assert counts == CrossingCounts(
        stops=1,
        observed=0,
        interpolated=0,
        too_far_apart=1,
        too_fast=0,
        unbracketed=0,
        away_from_stop=0,
    )


def test_a_step_at_exactly_60_mph_still_places_a_crossing(cross: Cross) -> None:
    # 60 miles an hour is 88 feet a second.
    crossings, _ = cross([stop(1, 1320.0)], ping(0, 0), ping(30, 2640))

    assert crossings[0][1:3] == (at(15), "interpolated")


def test_a_step_faster_than_a_bus_goes_leaves_its_stops_without_times(cross: Cross) -> None:
    # The reported position jumps 2,641 feet in 30 seconds, just over 60 miles an hour.
    crossings, counts = cross(
        [stop(1, 500.0), stop(2, 1800.0), stop(3, 3000.0)],
        ping(0, 0),
        ping(30, 2641),
        ping(60, 3500),
    )

    assert crossings == [
        ("S1", None, None, None, None, None),
        ("S2", None, None, None, None, None),
        ("S3", at(43), "interpolated", at(43), "interpolated", None),
    ]
    assert counts == CrossingCounts(
        stops=3,
        observed=0,
        interpolated=1,
        too_far_apart=0,
        too_fast=2,
        unbracketed=0,
        away_from_stop=0,
    )


def test_a_step_both_too_long_and_too_fast_counts_as_too_far_apart(cross: Cross) -> None:
    crossings, counts = cross([stop(1, 5000.0)], ping(0, 0), ping(121, 20000))

    assert crossings == [("S1", None, None, None, None, None)]
    assert (counts.too_far_apart, counts.too_fast) == (1, 0)


def test_a_stop_at_the_first_ping_with_none_short_of_it_has_no_times(cross: Cross) -> None:
    crossings, counts = cross([stop(1, 0.0), stop(2, 500.0)], ping(0, 0), ping(60, 1000))

    assert crossings == [
        ("S1", None, None, None, None, None),
        ("S2", at(30), "interpolated", at(30), "interpolated", None),
    ]
    assert counts.unbracketed == 1


def test_a_stop_exactly_at_a_later_ping_is_crossed_at_that_ping(cross: Cross) -> None:
    crossings, _ = cross([stop(1, 600.0)], ping(0, 0), ping(60, 600), ping(120, 1200))

    assert crossings[0][1:3] == (at(60), "interpolated")


def test_stops_beyond_the_pings_of_a_trip_were_not_passed(cross: Cross) -> None:
    stops = [stop(1, 100.0), stop(2, 500.0), stop(3, 5000.0)]

    crossings, _ = cross(stops, ping(0, 300), ping(60, 900))

    assert [crossing[0] for crossing in crossings] == ["S2"]


def test_each_segment_crosses_the_stops_of_its_own_pattern(cross: Cross) -> None:
    stops = [stop(1, 500.0), stop(1, 500.0, pid=502) | {"stpid": "P1"}]
    pings = (ping(0, 0), ping(60, 1000), ping(120, 0, pid=502), ping(180, 1000, pid=502))

    crossings, _ = cross(stops, *pings)

    assert [(crossing[0], crossing[1]) for crossing in crossings] == [
        ("S1", at(30)),
        ("P1", at(150)),
    ]


def test_a_segment_whose_pattern_was_never_defined_crosses_nothing(cross: Cross) -> None:
    crossings, counts = cross([stop(1, 500.0, pid=777)], ping(0, 0), ping(60, 1000))

    assert crossings == []
    assert counts.stops == 0


def test_a_detour_crossing_keeps_its_detour_mark(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(1, 500.0, dtrid="D-0001"))
    connection = ping_connection(ping(0, 0), ping(60, 1000))
    build_trip_pings(connection, DAY)
    find_segment_patterns(connection, InputFiles(store, connection, tmp_path))

    build_stop_crossings(connection)

    query = f"SELECT stpid, detoured FROM {BUS_STOP_CROSSINGS}"  # noqa: S608
    assert connection.execute(query).fetchall() == [("S1", True)]


def test_a_crossing_keeps_the_route_of_its_segment(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(1, 500.0))
    connection = ping_connection({**ping(0, 0), "rt": "22"}, {**ping(60, 1000), "rt": "22"})
    build_trip_pings(connection, DAY)
    find_segment_patterns(connection, InputFiles(store, connection, tmp_path))

    build_stop_crossings(connection)

    query = f"SELECT stpid, rt FROM {BUS_STOP_CROSSINGS}"  # noqa: S608
    assert connection.execute(query).fetchall() == [("S1", "22")]


def test_a_crossing_keeps_its_segment_direction(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(1, 500.0, rtdir="Northbound"))
    connection = ping_connection(ping(0, 0), ping(60, 1000))
    build_trip_pings(connection, DAY)
    find_segment_patterns(connection, InputFiles(store, connection, tmp_path))

    build_stop_crossings(connection)

    query = f"SELECT stpid, rtdir FROM {BUS_STOP_CROSSINGS}"  # noqa: S608
    assert connection.execute(query).fetchall() == [("S1", "Northbound")]
