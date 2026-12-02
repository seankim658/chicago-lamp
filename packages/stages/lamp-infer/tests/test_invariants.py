from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_infer.invariants import Broken, BrokenInvariantError, check_events

START = datetime(2026, 11, 28, 4, 0, tzinfo=UTC)
TRIP = "2026-11-27:1053:8001:20261128T040000Z"
OTHER = "2026-11-27:1053:8002:20261128T050000Z"

Event = tuple[str, int, int | None, int | None, int | None]
Check = Callable[..., None]


def at(seconds: int | None) -> datetime | None:
    return None if seconds is None else START + timedelta(seconds=seconds)


def event(
    stop_sequence: int,
    arrival: int | None,
    departure: int | None,
    travel: int | None = None,
    trip_key: str = TRIP,
) -> Event:
    """An event of the trip, its times in seconds from START."""
    return (trip_key, stop_sequence, arrival, departure, travel)


@pytest.fixture
def check(tmp_path: Path) -> Iterator[Check]:
    """Write the events to a file and check it."""
    connection = duckdb.connect()

    def run(*events: Event) -> None:
        path = tmp_path / "events.parquet"
        connection.execute(
            "CREATE OR REPLACE TABLE events (trip_key VARCHAR, stop_sequence INTEGER, "
            "arrival_dt TIMESTAMPTZ, departure_dt TIMESTAMPTZ, travel_time_seconds INTEGER)"
        )
        rows = [(key, seq, at(arr), at(dep), travel) for key, seq, arr, dep, travel in events]
        if rows:
            connection.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?)", rows)
        connection.execute(f"COPY events TO '{path}' (FORMAT parquet)")
        check_events(connection, path)

    yield run
    connection.close()


def broken_by(check: Check, *events: Event) -> tuple[Broken, ...]:
    with pytest.raises(BrokenInvariantError) as raised:
        check(*events)
    return raised.value.broken


def test_events_whose_times_go_on_pass(check: Check) -> None:
    check(event(1, 0, 60), event(2, 90, 90, travel=30), event(3, 120, 150, travel=30))


def test_two_stops_at_the_same_second_pass(check: Check) -> None:
    check(event(1, 0, 60), event(2, 60, 60, travel=0), event(3, 60, 60, travel=0))


def test_stops_without_times_pass(check: Check) -> None:
    check(event(1, 0, 60), event(2, None, None), event(3, 120, 120))


def test_an_empty_file_passes(check: Check) -> None:
    check()


def test_an_arrival_after_its_departure_is_broken(check: Check) -> None:
    broken = broken_by(check, event(1, 60, 0))

    assert broken == (Broken("arrival is not after departure", 1, (f"{TRIP} stop 1",)),)


def test_an_arrival_before_the_previous_departure_is_broken(check: Check) -> None:
    broken = broken_by(check, event(1, 0, 120), event(2, 90, 90))

    assert [each.rule for each in broken] == ["times don't go back as stops go on"]
    assert broken[0].examples == (f"{TRIP} stop 2",)


def test_a_time_before_one_from_beyond_a_stop_without_times_is_broken(check: Check) -> None:
    broken = broken_by(check, event(1, 0, 120), event(2, None, None), event(3, 90, 90))

    assert broken[0].examples == (f"{TRIP} stop 3",)


def test_stops_of_different_trips_are_not_compared(check: Check) -> None:
    check(event(1, 0, 600), event(1, 60, 60, trip_key=OTHER))


def test_a_negative_travel_time_is_broken(check: Check) -> None:
    broken = broken_by(check, event(1, 0, 60), event(2, 90, 90, travel=-1))

    assert [each.rule for each in broken] == ["travel time is not below 0"]


def test_a_stop_number_used_twice_in_a_trip_is_broken(check: Check) -> None:
    broken = broken_by(check, event(1, 0, 60), event(1, 0, 60))

    assert broken == (
        Broken(
            "each trip_key and stop_sequence appears once",
            2,
            (f"{TRIP} stop 1", f"{TRIP} stop 1"),
        ),
    )


def test_every_broken_rule_is_reported_with_its_count_and_three_examples(
    check: Check,
) -> None:
    events = [event(seq, 60 * seq, 60 * seq - 1) for seq in range(1, 6)]
    events.append(event(6, 0, 0, travel=-300))

    with pytest.raises(BrokenInvariantError) as raised:
        check(*events)

    first, *rest = raised.value.broken
    assert first == Broken(
        "arrival is not after departure",
        5,
        (f"{TRIP} stop 1", f"{TRIP} stop 2", f"{TRIP} stop 3"),
    )
    assert [each.rule for each in rest] == [
        "times don't go back as stops go on",
        "travel time is not below 0",
    ]
    assert str(raised.value).startswith(
        "the events break 3 event rules: arrival is not after departure, "
        f"broken by 5 rows such as {TRIP} stop 1, "
    )
