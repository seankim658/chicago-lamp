from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import duckdb
import pytest
from lamp_infer.rail_trips import RailTripPingCounts, build_rail_trip_pings
from lamp_infer.tables import RAIL_OTHER_DATE_TRIPS, RAIL_TRIP_PINGS

DAY = date(2026, 11, 27)
# 6 a.m. in Chicago on DAY.
MORNING = datetime(2026, 11, 27, 12, tzinfo=UTC)

TrainConnection = Callable[..., duckdb.DuckDBPyConnection]
Ping = dict[str, object]


def ping(
    minutes: float,
    station: str = "40900",
    destination: str = "95th/Dan Ryan",
    rn: str = "801",
    line: str = "red",
) -> Ping:
    """A ping prdt minutes after MORNING, polled 20 seconds later."""
    instant = MORNING + timedelta(minutes=minutes)
    return {
        "line": line,
        "rn": rn,
        "prdt_utc": instant,
        "poll_time_utc": instant + timedelta(seconds=20),
        "raw_path": f"raw/{instant.isoformat()}",
        "nextStaId": station,
        "nextStpId": "3" + station[1:],
        "destNm": destination,
        "trDr": "5",
    }


def build(
    make: TrainConnection, *pings: Ping
) -> tuple[duckdb.DuckDBPyConnection, RailTripPingCounts]:
    connection = make(*pings)
    return connection, build_rail_trip_pings(connection, DAY)


def trips(connection: duckdb.DuckDBPyConnection) -> list[tuple[str, int]]:
    """Each trip's key and how many pings it holds, in key order."""
    # The table name is a constant, so nothing is injected.
    return connection.execute(
        f"SELECT trip_key, count(*) FROM {RAIL_TRIP_PINGS} GROUP BY trip_key ORDER BY trip_key"  # noqa: S608
    ).fetchall()


def test_a_trip_is_keyed_by_its_date_line_run_and_first_ping(
    train_connection: TrainConnection,
) -> None:
    connection, counts = build(train_connection, ping(0), ping(1), ping(2))

    assert trips(connection) == [("2026-11-27:red:801:20261127T120000Z", 3)]
    assert (counts.trips, counts.kept) == (1, 3)


def test_a_destination_change_starts_a_new_trip(train_connection: TrainConnection) -> None:
    connection, counts = build(
        train_connection,
        ping(0, destination="Howard"),
        ping(1, destination="Howard"),
        ping(2, destination="95th/Dan Ryan"),
    )

    assert trips(connection) == [
        ("2026-11-27:red:801:20261127T120000Z", 2),
        ("2026-11-27:red:801:20261127T120200Z", 1),
    ]
    assert counts.destination_changes == 1


def test_a_loop_trip_stays_one_trip_round_the_loop_and_ends_at_the_far_end(
    train_connection: TrainConnection,
) -> None:
    brown = {"line": "brn", "rn": "401"}
    connection, counts = build(
        train_connection,
        ping(0, destination="Loop", **brown),
        ping(1, destination="Kimball", **brown),
        ping(2, destination="Kimball", **brown),
        ping(3, destination="Loop", **brown),
    )

    assert trips(connection) == [
        ("2026-11-27:brn:401:20261127T120000Z", 3),
        ("2026-11-27:brn:401:20261127T120300Z", 1),
    ]
    assert (counts.destination_changes, counts.loop_changes) == (1, 1)


def test_more_than_thirty_minutes_between_pings_starts_a_new_trip(
    train_connection: TrainConnection,
) -> None:
    connection, counts = build(train_connection, ping(0), ping(30), ping(60.5))

    assert trips(connection) == [
        ("2026-11-27:red:801:20261127T120000Z", 2),
        ("2026-11-27:red:801:20261127T130030Z", 1),
    ]
    assert counts.out_of_service == 1


def test_a_direction_change_alone_stays_within_a_trip(train_connection: TrainConnection) -> None:
    flipped = {**ping(1), "trDr": "1"}

    connection, _ = build(train_connection, ping(0), flipped, ping(2))

    assert trips(connection) == [("2026-11-27:red:801:20261127T120000Z", 3)]


def test_the_same_run_number_on_two_lines_is_two_trips(train_connection: TrainConnection) -> None:
    connection, _ = build(train_connection, ping(0), ping(0, line="blue"), ping(1))

    assert [key for key, _ in trips(connection)] == [
        "2026-11-27:blue:801:20261127T120000Z",
        "2026-11-27:red:801:20261127T120000Z",
    ]


def stations(*names: str, platforms: dict[int, str] | None = None) -> list[Ping]:
    """One ping a minute heading for each station in turn, with any platform given by index."""
    pings = [ping(minute, station=name) for minute, name in enumerate(names)]
    for index, platform in (platforms or {}).items():
        pings[index]["nextStpId"] = platform
    return pings


def test_a_run_naming_again_a_platform_it_left_starts_a_new_trip(
    train_connection: TrainConnection,
) -> None:
    connection, counts = build(
        train_connection, *stations("40900", "41000", "41100", "40900", "41200")
    )

    assert trips(connection) == [
        ("2026-11-27:red:801:20261127T120000Z", 3),
        ("2026-11-27:red:801:20261127T120300Z", 2),
    ]
    assert counts.repeat_splits == 1


def test_a_flicker_back_to_the_station_before_stays_within_a_trip(
    train_connection: TrainConnection,
) -> None:
    connection, counts = build(
        train_connection, *stations("40900", "41000", "40900", "41000", "41100")
    )

    assert trips(connection) == [("2026-11-27:red:801:20261127T120000Z", 5)]
    assert counts.repeat_splits == 0


def test_a_station_passed_again_on_its_other_platform_stays_within_a_trip(
    train_connection: TrainConnection,
) -> None:
    connection, _ = build(
        train_connection,
        *stations("40900", "41000", "41100", "40900", platforms={3: "30901"}),
    )

    assert trips(connection) == [("2026-11-27:red:801:20261127T120000Z", 4)]


def test_both_platforms_of_one_station_in_between_count_as_one_station(
    train_connection: TrainConnection,
) -> None:
    connection, _ = build(
        train_connection,
        *stations("40900", "41000", "41000", "40900", platforms={2: "31001"}),
    )

    assert trips(connection) == [("2026-11-27:red:801:20261127T120000Z", 4)]


def test_a_trip_that_repeats_twice_is_split_twice(train_connection: TrainConnection) -> None:
    connection, counts = build(
        train_connection,
        *stations("40900", "41000", "41100", "40900", "41000", "41100", "40900"),
    )

    assert trips(connection) == [
        ("2026-11-27:red:801:20261127T120000Z", 3),
        ("2026-11-27:red:801:20261127T120300Z", 3),
        ("2026-11-27:red:801:20261127T120600Z", 1),
    ]
    assert counts.repeat_splits == 2


def test_a_repeat_reaching_back_past_a_split_does_not_split_again(
    train_connection: TrainConnection,
) -> None:
    connection, counts = build(
        train_connection, *stations("40900", "41000", "41100", "40900", "41000")
    )

    assert trips(connection) == [
        ("2026-11-27:red:801:20261127T120000Z", 3),
        ("2026-11-27:red:801:20261127T120300Z", 2),
    ]
    assert counts.repeat_splits == 1


@pytest.mark.parametrize(
    ("start", "kept"),
    [
        # 11:50 p.m. the night before, running into the service date.
        (datetime(2026, 11, 27, 5, 50, tzinfo=UTC), False),
        # 11:50 p.m. on the service date, running into the next date.
        (datetime(2026, 11, 28, 5, 50, tzinfo=UTC), True),
        # Just after midnight at the end of the service date.
        (datetime(2026, 11, 28, 6, 0, 30, tzinfo=UTC), False),
    ],
)
def test_a_trip_belongs_to_the_chicago_date_of_its_first_ping(
    train_connection: TrainConnection, start: datetime, kept: bool
) -> None:
    pings = [
        {**ping(0), "prdt_utc": start + timedelta(minutes=minutes), "poll_time_utc": start}
        for minutes in (0, 5, 20)
    ]

    connection, counts = build(train_connection, *pings)

    assert counts.kept == (3 if kept else 0)
    assert counts.other_dates == (0 if kept else 3)
    assert len(trips(connection)) == (1 if kept else 0)


def test_a_trip_of_another_date_is_kept_as_when_it_ran_with_the_next_ping_of_its_run(
    train_connection: TrainConnection,
) -> None:
    # 11:55 p.m. on the day before the service date.
    late = datetime(2026, 11, 27, 5, 55, tzinfo=UTC)
    pings = [
        {**ping(0, destination="Howard"), "prdt_utc": late, "poll_time_utc": late},
        {
            **ping(0, destination="Howard"),
            "prdt_utc": late + timedelta(minutes=3),
            "poll_time_utc": late,
        },
        {
            **ping(0),
            "prdt_utc": late + timedelta(minutes=5, seconds=30),
            "poll_time_utc": late,
        },
    ]

    connection, _ = build(train_connection, *pings)

    # The table name is a constant, so nothing is injected.
    rows = connection.execute(f"SELECT * FROM {RAIL_OTHER_DATE_TRIPS}").fetchall()  # noqa: S608
    assert rows == [
        ("red", late, late + timedelta(minutes=3), late + timedelta(minutes=5, seconds=30))
    ]
    assert len(trips(connection)) == 1


def test_a_ping_polled_on_both_sides_of_midnight_is_kept_once(
    train_connection: TrainConnection,
) -> None:
    before = datetime(2026, 11, 28, 5, 59, 50, tzinfo=UTC)
    first = {**ping(0), "prdt_utc": before, "poll_time_utc": before}
    again = {**first, "poll_time_utc": before + timedelta(seconds=30), "raw_path": "raw/later"}

    connection, counts = build(train_connection, first, again)

    assert counts.kept == 1
    rows = connection.execute(f"SELECT collection_date FROM {RAIL_TRIP_PINGS}").fetchall()  # noqa: S608
    assert rows == [(DAY,)]


def test_a_ping_without_a_run_or_next_station_is_left_out_and_counted(
    train_connection: TrainConnection,
) -> None:
    connection, counts = build(
        train_connection,
        ping(0),
        {**ping(1), "nextStaId": ""},
        {**ping(2), "rn": None},
        ping(3),
    )

    assert trips(connection) == [("2026-11-27:red:801:20261127T120000Z", 2)]
    assert counts.without_run == 2
