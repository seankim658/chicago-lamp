from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_infer.inputs import InputFiles
from lamp_infer.rail_arrivals import RailArrivalCounts, build_rail_arrivals
from lamp_infer.rail_gtfs import load_rail_gtfs_ids
from lamp_infer.rail_trips import build_rail_trip_pings
from lamp_infer.tables import (
    GTFS_RAIL_PLATFORMS,
    GTFS_RAIL_ROUTE_STATIONS,
    GTFS_RAIL_ROUTES,
    RAIL_STATION_ARRIVALS,
)
from lamp_storage import LocalStore

DAY = date(2026, 11, 27)
# 6 a.m. in Chicago on DAY.
MORNING = datetime(2026, 11, 27, 12, tzinfo=UTC)
TRIP = "2026-11-27:red:801:20261127T120000Z"

TrainConnection = Callable[..., duckdb.DuckDBPyConnection]
Ping = dict[str, object]
Arrival = tuple[str, int, str, str, datetime | None, str | None]


def ping(seconds: int, station: str, destination: str = "Howard") -> Ping:
    """A Red Line ping prdt seconds after MORNING, heading for the station."""
    instant = MORNING + timedelta(seconds=seconds)
    return {
        "line": "red",
        "rn": "801",
        "prdt_utc": instant,
        "poll_time_utc": instant + timedelta(seconds=20),
        "raw_path": f"raw/{seconds}",
        "nextStaId": station,
        "nextStpId": f"platform {station}",
        "destNm": destination,
    }


def at(seconds: int) -> datetime:
    return MORNING + timedelta(seconds=seconds)


Build = Callable[..., tuple[list[Arrival], RailArrivalCounts]]


@pytest.fixture
def build(train_connection: TrainConnection, store: LocalStore, tmp_path: Path) -> Build:
    """Find the arrivals of the pings, against the Red Line stations given, or no schedule."""

    def run(
        *pings: Ping, red_stations: Sequence[str] | None = None
    ) -> tuple[list[Arrival], RailArrivalCounts]:
        connection = train_connection(*pings)
        load_rail_gtfs_ids(connection, InputFiles(store, connection, tmp_path), None)
        if red_stations is not None:
            connection.execute(f"INSERT INTO {GTFS_RAIL_ROUTES} VALUES ('Red')")  # noqa: S608
            for station in red_stations:
                connection.execute(
                    f"INSERT INTO {GTFS_RAIL_ROUTE_STATIONS} VALUES ('Red', ?)",  # noqa: S608
                    [station],
                )
        build_rail_trip_pings(connection, DAY)
        return arrivals_of(connection)

    return run


def arrivals_of(connection: duckdb.DuckDBPyConnection) -> tuple[list[Arrival], RailArrivalCounts]:
    counts = build_rail_arrivals(connection, DAY)
    # The table name is a constant, so nothing is injected.
    rows = connection.execute(
        "SELECT trip_key, arrival_seq, station, platform, arrival_dt, arrival_method "  # noqa: S608
        f"FROM {RAIL_STATION_ARRIVALS} ORDER BY trip_key, arrival_seq"
    ).fetchall()
    return rows, counts


def test_a_change_of_next_station_is_an_arrival_at_the_station_named_before(
    build: Build,
) -> None:
    arrivals, counts = build(
        ping(0, "Lake"),
        ping(30, "Lake"),
        ping(61, "Grand"),
        ping(90, "Chicago"),
    )

    assert arrivals == [
        (TRIP, 1, "Lake", "platform Lake", at(45), "poll_change"),
        (TRIP, 2, "Grand", "platform Grand", at(75), "poll_change"),
    ]
    assert counts == RailArrivalCounts(
        2,
        timed=2,
        too_far_apart=0,
        flickered=0,
        before_repeat_split=0,
        flicker_repeats=0,
        not_stopped_at=0,
    )


def test_an_arrival_between_pings_over_two_minutes_apart_has_no_time(
    build: Build,
) -> None:
    arrivals, counts = build(
        ping(0, "Lake"),
        ping(120, "Grand"),
        ping(241, "Chicago"),
    )

    assert arrivals == [
        (TRIP, 1, "Lake", "platform Lake", at(60), "poll_change"),
        (TRIP, 2, "Grand", "platform Grand", None, None),
    ]
    assert counts == RailArrivalCounts(
        2,
        timed=1,
        too_far_apart=1,
        flickered=0,
        before_repeat_split=0,
        flicker_repeats=0,
        not_stopped_at=0,
    )


def test_a_train_turning_back_at_the_end_of_its_line_is_not_a_flicker(
    build: Build,
) -> None:
    arrivals, counts = build(
        ping(0, "Jarvis"),
        ping(30, "Howard"),
        ping(60, "Jarvis", destination="95th/Dan Ryan"),
        ping(90, "Morse", destination="95th/Dan Ryan"),
    )

    next_trip = "2026-11-27:red:801:20261127T120100Z"
    assert arrivals == [
        (TRIP, 1, "Jarvis", "platform Jarvis", at(15), "poll_change"),
        (TRIP, 2, "Howard", "platform Howard", at(45), "poll_change"),
        (next_trip, 1, "Jarvis", "platform Jarvis", at(75), "poll_change"),
    ]
    assert counts.flickered == 0


def test_the_station_a_run_last_names_gives_no_arrival(build: Build) -> None:
    arrivals, counts = build(ping(0, "Lake"), ping(30, "Lake"))

    assert arrivals == []
    assert counts.arrivals == 0


def test_a_flicker_to_the_station_after_and_back_leaves_that_station_without_a_time(
    build: Build,
) -> None:
    arrivals, counts = build(
        ping(0, "Addison"),
        ping(30, "Southport"),
        ping(60, "Paulina"),
        ping(90, "Southport"),
        ping(120, "Belmont"),
    )

    assert arrivals == [
        (TRIP, 1, "Addison", "platform Addison", at(15), "poll_change"),
        (TRIP, 2, "Paulina", "platform Paulina", None, None),
        (TRIP, 3, "Southport", "platform Southport", at(105), "poll_change"),
    ]
    assert (counts.flickered, counts.flicker_repeats) == (1, 1)


def test_a_flicker_repeated_many_times_leaves_one_arrival_at_each_station(build: Build) -> None:
    pings = [ping(30 * step, station) for step, station in enumerate("XYXYXZ")]

    arrivals, counts = build(*pings)

    assert arrivals == [
        (TRIP, 1, "Y", "platform Y", None, None),
        (TRIP, 2, "X", "platform X", at(135), "poll_change"),
    ]
    assert (counts.flickered, counts.flicker_repeats) == (1, 3)


def test_a_flicker_the_run_never_leaves_gives_no_time_and_no_repeat(build: Build) -> None:
    arrivals, _ = build(ping(0, "X"), ping(30, "Y"), ping(60, "X"))

    assert arrivals == [(TRIP, 1, "Y", "platform Y", None, None)]


def test_an_arrival_at_a_station_the_route_never_stops_at_is_left_out(build: Build) -> None:
    pings = (ping(0, "Wilson"), ping(30, "Sheridan"), ping(60, "Belmont"), ping(90, "Fullerton"))

    arrivals, counts = build(*pings, red_stations=["Wilson", "Belmont"])

    assert [station for _, _, station, *_ in arrivals] == ["Wilson", "Belmont"]
    assert [sequence for _, sequence, *_ in arrivals] == [1, 2]
    assert counts.not_stopped_at == 1


def test_a_line_the_schedule_has_no_route_for_keeps_every_arrival(build: Build) -> None:
    pings = (ping(0, "Wilson"), ping(30, "Sheridan"), ping(60, "Belmont"))

    arrivals, counts = build(*pings, red_stations=None)

    assert [station for _, _, station, *_ in arrivals] == ["Wilson", "Sheridan"]
    assert counts.not_stopped_at == 0


def test_an_arrival_carries_the_gtfs_route_platform_and_station_it_matches(
    train_connection: TrainConnection, store: LocalStore, tmp_path: Path
) -> None:
    connection = train_connection(ping(0, "Wilson"), ping(30, "Sheridan"), ping(60, "Belmont"))
    load_rail_gtfs_ids(connection, InputFiles(store, connection, tmp_path), None)
    # The table names are constants, so nothing is injected.
    connection.execute(f"INSERT INTO {GTFS_RAIL_ROUTES} VALUES ('Red')")  # noqa: S608
    for station in ("Wilson", "Sheridan"):
        connection.execute(
            f"INSERT INTO {GTFS_RAIL_ROUTE_STATIONS} VALUES ('Red', ?)",  # noqa: S608
            [station],
        )
    connection.execute(
        f"INSERT INTO {GTFS_RAIL_PLATFORMS} VALUES ('platform Wilson', 'Wilson')"  # noqa: S608
    )
    build_rail_trip_pings(connection, DAY)
    build_rail_arrivals(connection, DAY)

    rows = connection.execute(
        f"SELECT station, route_id, stop_id, parent_station FROM {RAIL_STATION_ARRIVALS} "  # noqa: S608
        "ORDER BY arrival_seq"
    ).fetchall()

    assert rows == [
        ("Wilson", "Red", "platform Wilson", "Wilson"),
        ("Sheridan", "Red", None, None),
    ]


def test_the_arrival_just_before_a_repeated_platform_has_no_time(build: Build) -> None:
    arrivals, counts = build(
        ping(0, "Lake"),
        ping(30, "Grand"),
        ping(60, "Chicago"),
        ping(90, "Lake"),
        ping(120, "Grand"),
    )

    next_trip = "2026-11-27:red:801:20261127T120130Z"
    assert arrivals == [
        (TRIP, 1, "Lake", "platform Lake", at(15), "poll_change"),
        (TRIP, 2, "Grand", "platform Grand", at(45), "poll_change"),
        (TRIP, 3, "Chicago", "platform Chicago", None, None),
        (next_trip, 1, "Lake", "platform Lake", at(105), "poll_change"),
    ]
    assert (counts.timed, counts.before_repeat_split) == (3, 1)
