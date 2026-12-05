from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import duckdb
from lamp_infer.rail_arrivals import RailArrivalCounts, build_rail_arrivals
from lamp_infer.rail_trips import build_rail_trip_pings
from lamp_infer.tables import RAIL_STATION_ARRIVALS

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


def build(make: TrainConnection, *pings: Ping) -> tuple[list[Arrival], RailArrivalCounts]:
    connection = make(*pings)
    build_rail_trip_pings(connection, DAY)
    counts = build_rail_arrivals(connection)
    # The table name is a constant, so nothing is injected.
    rows = connection.execute(
        "SELECT trip_key, arrival_seq, station, platform, arrival_dt, arrival_method "  # noqa: S608
        f"FROM {RAIL_STATION_ARRIVALS} ORDER BY trip_key, arrival_seq"
    ).fetchall()
    return rows, counts


def test_a_change_of_next_station_is_an_arrival_at_the_station_named_before(
    train_connection: TrainConnection,
) -> None:
    arrivals, counts = build(
        train_connection,
        ping(0, "Lake"),
        ping(30, "Lake"),
        ping(61, "Grand"),
        ping(90, "Chicago"),
    )

    assert arrivals == [
        (TRIP, 1, "Lake", "platform Lake", at(45), "poll_change"),
        (TRIP, 2, "Grand", "platform Grand", at(75), "poll_change"),
    ]
    assert counts == RailArrivalCounts(arrivals=2, timed=2, too_far_apart=0)


def test_an_arrival_between_pings_over_two_minutes_apart_has_no_time(
    train_connection: TrainConnection,
) -> None:
    arrivals, counts = build(
        train_connection,
        ping(0, "Lake"),
        ping(120, "Grand"),
        ping(241, "Chicago"),
    )

    assert arrivals == [
        (TRIP, 1, "Lake", "platform Lake", at(60), "poll_change"),
        (TRIP, 2, "Grand", "platform Grand", None, None),
    ]
    assert counts == RailArrivalCounts(arrivals=2, timed=1, too_far_apart=1)


def test_the_last_station_of_a_trip_is_reached_as_the_next_trip_begins(
    train_connection: TrainConnection,
) -> None:
    arrivals, _ = build(
        train_connection,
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


def test_the_station_a_run_last_names_gives_no_arrival(train_connection: TrainConnection) -> None:
    arrivals, counts = build(train_connection, ping(0, "Lake"), ping(30, "Lake"))

    assert arrivals == []
    assert counts.arrivals == 0
