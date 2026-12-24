import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import cast

import duckdb
import pytest
from lamp_infer.day import DayInference, ModeWork, Output, Workspace
from lamp_infer.rail_day import GatheredRailDay, RailGathering
from lamp_infer.rail_events import RailEventOutput
from lamp_infer.rail_trip_coverage import RailTripCoverageOutput
from lamp_schemas import Feed, Mode, compacted_key, event_key, trip_coverage_key
from lamp_storage import LocalStore

BEFORE = date(2026, 11, 26)
DAY = date(2026, 11, 27)
NEXT = date(2026, 11, 28)
VERSION = "ddbf306e" + "0" * 56
STATION_COUNT = 7

Row = dict[str, object]
Gtfs = dict[str, list[tuple[str | None, ...]]]
CoverageRow = tuple[str | None, int | None, int, int, int, int, int]


def chicago(day: date, hour: int, minute: int = 0) -> datetime:
    """An instant given as Chicago standard time, which late November is in."""
    return datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(
        hours=hour + 6, minutes=minute
    )


def train(start: datetime, rn: str, stations: int = STATION_COUNT, line: str = "red") -> list[Row]:
    """A run naming each station in turn a minute apart, so it reaches all but the last."""
    return [
        {
            "line": line,
            "rn": rn,
            "destNm": "Howard",
            "nextStaId": f"4{index}",
            "nextStpId": f"3{index}",
            "prdt_utc": start + timedelta(minutes=index),
            "poll_time_utc": start + timedelta(minutes=index),
        }
        for index in range(stations)
    ]


def naming(
    start: datetime,
    rn: str,
    trip_id: str,
    start_date: date = DAY,
    line: str = "Red",
) -> list[Row]:
    """GTFS-Realtime positions of the run naming the trip while its train from start runs."""
    return [
        {
            "vehicle_id": rn,
            "timestamp_utc": start + timedelta(minutes=minute, seconds=30),
            "trip_trip_id": trip_id,
            "trip_route_id": line,
            "trip_start_date": start_date.strftime("%Y%m%d"),
            "trip_start_time": "08:00:00",
        }
        for minute in range(1, 3)
    ]


def on_date(rows: Sequence[Row], column: str, day: date) -> list[Row]:
    """The rows whose instant in the column falls on the Chicago date."""
    start, end = chicago(day, 0), chicago(day + timedelta(days=1), 0)
    return [row for row in rows if start <= cast(datetime, row[column]) < end]


def cancelled(trip_id: str) -> Row:
    return {
        "trip_trip_id": trip_id,
        "trip_route_id": "Red",
        "trip_start_date": DAY.strftime("%Y%m%d"),
        "trip_start_time": "08:00:00",
        "trip_schedule_relationship": "CANCELED",
        "timestamp_utc": chicago(DAY, 6),
    }


def gtfs(*trips: tuple[str, str, str, str]) -> Gtfs:
    """The rail GTFS, with each trip given as its ID, service, route and start time."""
    platforms = range(STATION_COUNT)
    return {
        "routes": [("Red", "1"), ("Y", "1"), ("22", "3")],
        "stops": [(f"3{index}", f"4{index}") for index in platforms],
        "trips": [(route, "0", None, trip_id, service) for trip_id, service, route, _ in trips],
        "stop_times": [
            (trip_id, str(index + 1), start, start, f"3{index}")
            for trip_id, _, _, start in trips
            for index in platforms
        ],
    }


@pytest.fixture
def infer(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    put_trains: Callable[..., None],
    put_positions: Callable[..., None],
    put_service_dates: Callable[..., None],
    put_gtfs: Callable[..., None],
    put_trip_updates: Callable[..., None],
) -> Callable[..., list[CoverageRow]]:
    """Infer DAY and return its coverage rows, with each ping and position in its own date's file.

    Each row is route, direction, block start hour, scheduled trips, seen
    trips, cancelled trips and unscheduled trips.
    """

    def run(
        schedule: Gtfs,
        *trains: list[Row],
        positions: Sequence[Row] = (),
        updates: Sequence[Row] = (),
        services: Mapping[date, Sequence[str]] | None = None,
    ) -> list[CoverageRow]:
        put_trains(BEFORE)
        pings = [ping for train_pings in trains for ping in train_pings]
        for day in (DAY, NEXT):
            put_trains(day, *on_date(pings, "prdt_utc", day))
            put_positions(day, *on_date(positions, "timestamp_utc", day))
        put_trip_updates(DAY, *updates)
        put_trip_updates(NEXT)
        running = {DAY: ["wk"], NEXT: ["sat"]} if services is None else services
        put_service_dates([(DAY, VERSION), (NEXT, VERSION)], running)
        put_gtfs(VERSION, **schedule)
        output = RailTripCoverageOutput(store, "0.0.0")
        rail = ModeWork(RailGathering(store), [output])
        assert DayInference(Workspace(work_dir), [rail]).infer(DAY)
        return read_coverage(store, tmp_path)

    return run


def read_coverage(store: LocalStore, tmp_path: Path) -> list[CoverageRow]:
    path = tmp_path / "coverage.parquet"
    path.write_bytes(store.get(trip_coverage_key(Mode.RAIL, DAY)))
    columns = (
        "route_id, direction_id, block_start_hour, scheduled_trips, seen_trips, cancelled_trips, "
        "unscheduled_trips"
    )
    return duckdb.read_parquet(str(path)).select(columns).fetchall()


Infer = Callable[..., list[CoverageRow]]


def test_a_block_counts_its_seen_and_cancelled_trips(infer: Infer) -> None:
    schedule = gtfs(
        ("A", "wk", "Red", "08:00:00"),
        ("B", "wk", "Red", "08:10:00"),
        ("C", "wk", "Red", "08:20:00"),
    )
    start = chicago(DAY, 8)

    rows = infer(
        schedule, train(start, "801"), positions=naming(start, "801", "A"), updates=[cancelled("B")]
    )

    assert rows == [("Red", 0, 6, 3, 1, 1, 0)]


def test_a_train_timed_at_fewer_than_5_stations_sees_nothing(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "Red", "08:00:00"))
    start = chicago(DAY, 8)

    # Five pings give four arrivals, since the last station named is never reached.
    rows = infer(schedule, train(start, "801", stations=5), positions=naming(start, "801", "A"))

    assert rows == [("Red", 0, 6, 1, 0, 0, 0)]


def test_blocks_run_from_midnight_to_midnight_of_the_date_alone(infer: Infer) -> None:
    schedule = gtfs(
        ("A", "wk", "Red", "00:05:00"),
        ("B", "wk", "Red", "23:55:00"),
        ("N", "sat", "Red", "00:05:00"),
    )

    rows = infer(schedule)

    assert rows == [("Red", 0, 0, 1, 0, 0, 0), ("Red", 0, 21, 1, 0, 0, 0)]


def test_an_evening_trip_is_seen_on_a_train_first_seen_after_midnight(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    schedule = gtfs(("A", "wk", "Red", "23:50:00"))
    start = chicago(NEXT, 0, 3)

    rows = infer(schedule, train(start, "801"), positions=naming(start, "801", "A"))

    assert rows == [("Red", 0, 21, 1, 1, 0, 0)]
    assert "1 of its trips matched to trains first seen after midnight" in caplog.text


def test_an_evening_trip_hours_late_is_still_seen_after_midnight(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "Red", "21:30:00"))
    start = chicago(NEXT, 1, 30)

    rows = infer(schedule, train(start, "801"), positions=naming(start, "801", "A"))

    assert rows == [("Red", 0, 21, 1, 1, 0, 0)]


def test_a_trip_named_for_a_date_its_service_skips_is_unscheduled_after_midnight(
    infer: Infer,
) -> None:
    schedule = gtfs(("A", "wk", "Red", "00:05:00"), ("S", "sat", "Red", "00:05:00"))
    start = chicago(NEXT, 0, 5)

    # The train runs the next date's trip, which the feed dates a day early.
    rows = infer(schedule, train(start, "801"), positions=naming(start, "801", "S"))

    assert rows == [("Red", 0, 0, 1, 0, 0, 1)]


def test_a_trip_seen_on_both_sides_of_midnight_counts_once(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "Red", "23:40:00"))
    evening, night = chicago(DAY, 23, 41), chicago(NEXT, 0, 3)

    rows = infer(
        schedule,
        train(evening, "801"),
        train(night, "802"),
        positions=[*naming(evening, "801", "A"), *naming(night, "802", "A")],
    )

    assert rows == [("Red", 0, 21, 1, 1, 0, 0)]


def test_the_next_dates_run_of_the_same_trip_sees_nothing(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "Red", "00:05:00"))
    start = chicago(NEXT, 0, 5)

    rows = infer(
        schedule,
        train(start, "801"),
        positions=naming(start, "801", "A", start_date=NEXT),
        services={DAY: ["wk"], NEXT: ["wk"]},
    )

    assert rows == [("Red", 0, 0, 1, 0, 0, 0)]


def test_a_trip_starting_at_24_00_is_left_out_with_a_warning(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    schedule = gtfs(("A", "wk", "Red", "23:55:00"), ("B", "wk", "Red", "24:00:00"))

    rows = infer(schedule)

    assert rows == [("Red", 0, 21, 1, 0, 0, 0)]
    expected = "1 scheduled rail trips start after the service date ends, so they count in no file"
    assert expected in caplog.text


def test_the_yellow_line_and_buses_are_left_out_even_when_seen(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    schedule = gtfs(
        ("A", "wk", "Red", "08:00:00"), ("Y1", "wk", "Y", "08:00:00"), ("B", "wk", "22", "08:00:00")
    )
    start = chicago(DAY, 8)

    rows = infer(
        schedule, train(start, "591", line="y"), positions=naming(start, "591", "Y1", line="Y")
    )

    assert rows == [("Red", 0, 6, 1, 0, 0, 0)]
    assert "0 of 1 scheduled rail trips seen" in caplog.text
    assert "0 seen that start outside the service date" in caplog.text


def test_a_seen_trip_of_another_days_timetable_is_unscheduled(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "Red", "08:00:00"), ("S", "sun", "Red", "09:10:00"))
    start = chicago(DAY, 8)

    rows = infer(schedule, train(start, "801"), positions=naming(start, "801", "S"))

    assert rows == [("Red", 0, 6, 1, 0, 0, 0), ("Red", 0, 9, 0, 0, 0, 1)]


def test_a_missing_trip_updates_file_fails_the_coverage_alone(
    store: LocalStore, work_dir: Path, infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    infer(gtfs(("A", "wk", "Red", "08:00:00")))
    store.delete(trip_coverage_key(Mode.RAIL, DAY))
    missing = compacted_key(Feed.GTFSRT_TRIP_UPDATES, NEXT)
    store.delete(missing)
    outputs: list[Output[GatheredRailDay]] = [
        RailTripCoverageOutput(store, "0.0.0"),
        RailEventOutput(store, "0.0.0"),
    ]

    assert not DayInference(Workspace(work_dir), [ModeWork(RailGathering(store), outputs)]).infer(
        DAY
    )

    assert store.exists(event_key(Mode.RAIL, DAY))
    assert not store.exists(trip_coverage_key(Mode.RAIL, DAY))
    assert f"could not write rail trip coverage for service date {DAY}: {missing}" in caplog.text
