from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_infer.crossings import build_stop_crossings
from lamp_infer.headways import HeadwayCounts, build_headways
from lamp_infer.inputs import InputFiles
from lamp_infer.journeys import build_segment_journeys
from lamp_infer.patterns import find_segment_patterns
from lamp_infer.tables import BUS_HEADWAYS
from lamp_infer.trips import build_trip_pings
from lamp_storage import LocalStore

DAY = date(2026, 11, 27)
EARLIER_DAY = date(2026, 11, 26)
# 10 pm on 27 November in Chicago.
START = datetime(2026, 11, 28, 4, 0, tzinfo=UTC)

Row = dict[str, object]
MakeConnection = Callable[..., duckdb.DuckDBPyConnection]
PutPatterns = Callable[..., None]
Headway = tuple[str, object]

# Every ping and stop here stands at the same spot, so distance along the
# pattern alone decides which stop a ping is at.
PING_PLACE = {"lat": "41.8781", "lon": "-87.6298"}
STOP_PLACE = {"lat": 41.8781, "lon": -87.6298}

NORTH = 501
SOUTH = 502
NORTH_BRANCH = 503


def bus(vid: str, *steps: tuple[int, int], pid: int = NORTH, **fields: object) -> list[Row]:
    """A bus's pings, each step its seconds after START and its distance along the pattern."""
    trip = {"tatripid": f"T{vid}", "stsd": DAY.isoformat(), "vid": vid, "pid": pid, "rt": "22"}
    pings: list[Row] = []
    for seconds, pdist in steps:
        instant = START + timedelta(seconds=seconds)
        pings.append(
            {"poll_time_utc": instant, "tmstmp_utc": instant, "pdist": pdist, **trip, **PING_PLACE}
        )
    return [{**ping, **fields} for ping in pings]


def stop(pid: int, rtdir: str, stpid: str = "S1", pdist: float = 500.0) -> Row:
    point = {"pid": pid, "rtdir": rtdir, "point_list": "pt", "seq": 1, "typ": "S"}
    return {**point, "stpid": stpid, "pdist": pdist, **STOP_PLACE}


STOPS = [stop(NORTH, "Northbound"), stop(SOUTH, "Southbound"), stop(NORTH_BRANCH, "Northbound")]


@pytest.fixture
def headways(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> Callable[..., tuple[list[Headway], HeadwayCounts]]:
    """Work out the headways of the buses, and return each departure's vid and headway."""

    def run(*buses: list[Row]) -> tuple[list[Headway], HeadwayCounts]:
        put_patterns(DAY, *STOPS)
        connection = ping_connection(*[ping for each in buses for ping in each])
        build_trip_pings(connection, DAY)
        find_segment_patterns(connection, InputFiles(store, connection, tmp_path))
        build_segment_journeys(connection)
        build_stop_crossings(connection)
        counts = build_headways(connection, DAY)
        # The table name is a constant, so nothing is injected.
        query = f"SELECT vid, headway_seconds FROM {BUS_HEADWAYS} ORDER BY ALL"  # noqa: S608
        return connection.execute(query).fetchall(), counts

    return run


Headways = Callable[..., tuple[list[Headway], HeadwayCounts]]

# Each bus crosses the stop 30 seconds after its first ping.
FIRST = bus("1", (0, 0), (60, 1000))
SECOND = bus("2", (300, 0), (360, 1000))


def test_a_departure_follows_the_previous_bus_at_the_stop(headways: Headways) -> None:
    rows, counts = headways(FIRST, SECOND)

    assert rows == [("1", None), ("2", 300)]
    assert counts == HeadwayCounts(2, 1, 0, 1, 0, 0)


def test_a_bus_on_another_pattern_of_the_route_and_direction_counts(
    headways: Headways,
) -> None:
    branch = bus("2", (300, 0), (360, 1000), pid=NORTH_BRANCH)

    rows, _ = headways(FIRST, branch)

    assert rows == [("1", None), ("2", 300)]


def test_a_bus_in_the_other_direction_does_not_count(headways: Headways) -> None:
    south = bus("3", (100, 0), (160, 1000), pid=SOUTH)

    rows, _ = headways(FIRST, south, SECOND)

    assert rows == [("1", None), ("2", 300), ("3", None)]


def test_a_bus_on_another_route_does_not_count(headways: Headways) -> None:
    other_route = bus("3", (100, 0), (160, 1000), rt="X22")

    rows, _ = headways(FIRST, other_route, SECOND)

    assert rows == [("1", None), ("2", 300), ("3", None)]


def test_buses_leaving_in_the_same_second_are_taken_in_trip_order(headways: Headways) -> None:
    alongside = bus("3", (300, 0), (360, 1000))

    rows, _ = headways(FIRST, alongside, SECOND)

    assert rows == [("1", None), ("2", 300), ("3", 0)]


def test_a_bus_of_unknown_time_that_may_have_left_between_leaves_no_headway(
    headways: Headways,
) -> None:
    # Its pings are three minutes apart, so its time at the stop is unknown,
    # and it passed the stop somewhere between them.
    unseen = bus("3", (100, 0), (280, 1000))

    rows, counts = headways(FIRST, unseen, SECOND)

    assert rows == [("1", None), ("2", None)]
    assert counts.unseen_bus_between == 1


def test_a_bus_of_unknown_time_that_passed_before_both_does_not_count(
    headways: Headways,
) -> None:
    unseen_before = bus("3", (-400, 0), (-200, 1000))

    rows, counts = headways(FIRST, unseen_before, SECOND)

    assert rows == [("1", None), ("2", 300)]
    assert counts.unseen_bus_between == 0


def test_a_bus_of_unknown_time_in_the_other_direction_does_not_count(
    headways: Headways,
) -> None:
    unseen_south = bus("3", (100, 0), (280, 1000), pid=SOUTH)

    rows, _ = headways(FIRST, unseen_south, SECOND)

    assert rows == [("1", None), ("2", 300)]


def test_a_bus_of_another_service_date_in_service_between_leaves_no_headway(
    headways: Headways,
) -> None:
    overnight = bus("4", (100, 0), (160, 1000), stsd=EARLIER_DAY.isoformat())

    rows, counts = headways(FIRST, overnight, SECOND)

    assert rows == [("1", None), ("2", None)]
    assert counts.other_service_date_between == 1


def test_a_bus_of_another_service_date_on_another_route_does_not_count(
    headways: Headways,
) -> None:
    overnight = bus("4", (100, 0), (160, 1000), stsd=EARLIER_DAY.isoformat(), rt="9")

    rows, _ = headways(FIRST, overnight, SECOND)

    assert rows == [("1", None), ("2", 300)]


def test_a_bus_of_another_service_date_out_of_service_between_does_not_count(
    headways: Headways,
) -> None:
    earlier = bus("4", (-600, 0), (-500, 1000), stsd=EARLIER_DAY.isoformat())

    rows, _ = headways(FIRST, earlier, SECOND)

    assert rows == [("1", None), ("2", 300)]


def test_a_departure_without_a_known_time_has_no_headway(headways: Headways) -> None:
    unseen = bus("3", (400, 0), (580, 1000))

    rows, counts = headways(FIRST, SECOND, unseen)

    assert rows == [("1", None), ("2", 300)]
    assert counts.departures == 2
