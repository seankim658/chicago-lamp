import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_duck import quote
from lamp_infer.bus_day import BusGathering, GatheredBusDay
from lamp_infer.bus_events import BusEventOutput
from lamp_infer.bus_trip_coverage import BusTripCoverageOutput
from lamp_infer.day import DayInference, ModeWork, Output, Workspace
from lamp_infer.trip_coverage import MIN_TIMED_STOPS
from lamp_schemas import SERVICE_DATES_KEY, Feed, Mode, compacted_key, event_key, trip_coverage_key
from lamp_storage import LocalStore

DAY = date(2026, 11, 27)
NEXT = date(2026, 11, 28)
VERSION = "ddbf306e" + "0" * 56
OTHER_VERSION = "f" * 64
NORTH_PID = 501
SOUTH_PID = 502
STOP_COUNT = 6
STOP_FEET = 1000

Row = dict[str, object]
Gtfs = dict[str, list[tuple[str | None, ...]]]
CoverageRow = tuple[str | None, int | None, int, int, int, int, int]

# Every ping and stop here stands at the same spot, so distance along the
# pattern alone decides which stop a ping is at.
PING_PLACE = {"lat": "41.8781", "lon": "-87.6298"}
STOP_PLACE = {"lat": 41.8781, "lon": -87.6298}


def chicago(day: date, hour: int, minute: int = 0) -> datetime:
    """An instant given as Chicago standard time, which late November is in."""
    return datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(
        hours=hour + 6, minutes=minute
    )


def journey(
    start: datetime, bus: str, pid: int = NORTH_PID, stops: int = STOP_COUNT, day: date = DAY
) -> list[Row]:
    """A bus of the service date on route 22 seen at each of its pattern's first stops."""
    trip = {"tatripid": f"T{bus}", "stsd": day.isoformat(), "vid": bus, "pid": pid, "rt": "22"}
    pings = []
    for index in range(stops):
        instant = start + timedelta(minutes=index)
        pings.append(
            {
                "poll_time_utc": instant,
                "tmstmp_utc": instant,
                "pdist": index * STOP_FEET,
                **trip,
                **PING_PLACE,
            }
        )
    return pings


def pattern(pid: int, rtdir: str) -> list[Row]:
    point = {"pid": pid, "rtdir": rtdir, "point_list": "pt", "typ": "S"}
    return [
        {
            **point,
            "seq": seq,
            "stpid": f"S{seq}",
            "pdist": float((seq - 1) * STOP_FEET),
            **STOP_PLACE,
        }
        for seq in range(1, STOP_COUNT + 1)
    ]


STOPS = [
    *pattern(NORTH_PID, "Northbound"),
    *pattern(SOUTH_PID, "Southbound"),
]


def gtfs(*trips: tuple[str, str, str, str]) -> Gtfs:
    """Route 22's GTFS, with each trip given as its ID, service, direction_id and start time.

    Every trip stops at each of the pattern's stops at its start time, so a
    journey along the pattern shares all its stops with any trip it names.
    """
    return {
        "routes": [("22", "3"), ("Red", "1")],
        "stops": [(f"S{seq}",) for seq in range(1, STOP_COUNT + 1)],
        "trips": [
            ("22", direction, "North" if direction == "0" else "South", trip_id, service)
            for trip_id, service, direction, _ in trips
        ],
        "stop_times": [
            (trip_id, str(seq), start, start, f"S{seq}")
            for trip_id, _, _, start in trips
            for seq in range(1, STOP_COUNT + 1)
        ],
    }


def numbered(schedule: Gtfs, numbers: Mapping[str, str]) -> Gtfs:
    """The schedule with each trip's schd_trip_id, the short number CTA's feed can name it by."""
    trips = [(*trip, numbers.get(str(trip[3]))) for trip in schedule["trips"]]
    return {**schedule, "trips": trips}


def naming(
    start: datetime, bus: str, trip_id: str, start_time: str, start_date: date = DAY
) -> list[Row]:
    """GTFS-Realtime positions of the bus naming the trip while its journey from start runs."""
    return [
        {
            "vehicle_id": bus,
            "timestamp_utc": start + timedelta(minutes=minute),
            "trip_trip_id": trip_id,
            "trip_route_id": "22",
            "trip_start_date": start_date.strftime("%Y%m%d"),
            "trip_start_time": start_time,
        }
        for minute in range(1, STOP_COUNT - 1)
    ]


def cancelled(trip_id: str, start_time: str, start_date: date = DAY) -> Row:
    """A trip update marking the trip CANCELED under its own ID."""
    return {
        "trip_trip_id": trip_id,
        "trip_route_id": "22",
        "trip_start_date": start_date.strftime("%Y%m%d"),
        "trip_start_time": start_time,
        "trip_schedule_relationship": "CANCELED",
        "timestamp_utc": chicago(DAY, 6),
    }


def modified(affected_trip_id: str, marked_at: datetime, relationship: str = "CANCELED") -> Row:
    """A trip update of a detoured trip's modification, with no start date, like CTA's."""
    return {
        "trip_trip_id": "M1",
        "trip_route_id": "22",
        "trip_schedule_relationship": relationship,
        "trip_modified_trip_modifications_id": "trip_modifications_1",
        "trip_modified_trip_affected_trip_id": affected_trip_id,
        "timestamp_utc": marked_at,
    }


@pytest.fixture
def infer(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    put_pings: Callable[..., None],
    put_positions: Callable[..., None],
    put_patterns: Callable[..., None],
    put_service_dates: Callable[..., None],
    put_gtfs: Callable[..., None],
    put_trip_updates: Callable[..., None],
) -> Callable[..., list[CoverageRow] | None]:
    """Infer DAY and return its coverage rows, or None when the output failed.

    Each row is route, direction, block start hour, scheduled trips, seen
    trips, cancelled trips and unscheduled trips. Trip updates go in DAY's collection date, and
    next_updates in the next one's.
    """

    def run(
        schedule: Gtfs,
        *journeys: list[Row],
        positions: Sequence[Row] = (),
        updates: Sequence[Row] = (),
        next_updates: Sequence[Row] = (),
        services: Mapping[date, Sequence[str]] | None = None,
        next_version: str = VERSION,
        next_schedule: Gtfs | None = None,
        day: date = DAY,
    ) -> list[CoverageRow] | None:
        following = day + timedelta(days=1)
        put_pings(day, *[ping for pings in journeys for ping in pings])
        put_pings(following)
        put_positions(day, *positions)
        put_positions(following)
        put_trip_updates(day, *updates)
        put_trip_updates(following, *next_updates)
        put_patterns(day, *STOPS)
        running = {day: ["wk"], following: ["sat"]} if services is None else services
        put_service_dates([(day, VERSION), (following, next_version)], running)
        put_gtfs(VERSION, **schedule)
        if next_schedule is not None:
            put_gtfs(next_version, **next_schedule)
        output = BusTripCoverageOutput(store, "0.0.0")
        if not DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), [output])]).infer(
            day
        ):
            return None
        return read_coverage(store, tmp_path, day)

    return run


def read_coverage(store: LocalStore, tmp_path: Path, day: date) -> list[CoverageRow]:
    path = tmp_path / "coverage.parquet"
    path.write_bytes(store.get(trip_coverage_key(Mode.BUS, day)))
    columns = (
        "route_id, direction_id, block_start_hour, scheduled_trips, seen_trips, cancelled_trips, "
        "unscheduled_trips"
    )
    return duckdb.read_parquet(str(path)).select(columns).fetchall()


Infer = Callable[..., list[CoverageRow] | None]


def test_a_block_counts_its_scheduled_trips_and_those_a_journey_was_matched_to(
    infer: Infer,
) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("B", "wk", "0", "08:20:00"))
    start = chicago(DAY, 8)

    rows = infer(schedule, journey(start, "8001"), positions=naming(start, "8001", "A", "08:05:00"))

    assert rows == [("22", 0, 6, 2, 1, 0, 0)]


def test_a_trip_two_journeys_were_matched_to_is_seen_once(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"))
    first, second = chicago(DAY, 8), chicago(DAY, 8, 30)

    rows = infer(
        schedule,
        journey(first, "8001"),
        journey(second, "8002"),
        positions=[
            *naming(first, "8001", "A", "08:05:00"),
            *naming(second, "8002", "A", "08:05:00"),
        ],
    )

    assert rows == [("22", 0, 6, 1, 1, 0, 0)]


def test_a_journey_matched_to_no_trip_sees_none(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"))

    rows = infer(schedule, journey(chicago(DAY, 8), "8001"))

    assert rows == [("22", 0, 6, 1, 0, 0, 0)]


def test_a_seen_trip_counts_in_its_own_block_not_its_journeys(infer: Infer) -> None:
    schedule = gtfs(("C", "wk", "0", "09:05:00"))
    start = chicago(DAY, 8, 50)

    rows = infer(schedule, journey(start, "8001"), positions=naming(start, "8001", "C", "09:05:00"))

    assert rows == [("22", 0, 9, 1, 1, 0, 0)]


def test_each_direction_and_block_is_counted_apart(infer: Infer) -> None:
    schedule = gtfs(
        ("A", "wk", "0", "08:05:00"), ("B", "wk", "1", "08:05:00"), ("C", "wk", "0", "17:00:00")
    )
    start = chicago(DAY, 8)

    rows = infer(
        schedule,
        journey(start, "8001"),
        journey(start, "8002", pid=SOUTH_PID),
        positions=[
            *naming(start, "8001", "A", "08:05:00"),
            *naming(start, "8002", "B", "08:05:00"),
        ],
    )

    assert rows == [("22", 0, 6, 1, 1, 0, 0), ("22", 0, 15, 1, 0, 0, 0), ("22", 1, 6, 1, 1, 0, 0)]


def test_the_night_after_takes_the_next_dates_trips_before_3_am(infer: Infer) -> None:
    # This date's own trip before 3 a.m. belongs to the night before. CTA names
    # the next date's 01:30 trip by this date and 25:30, as it does after midnight.
    schedule = gtfs(("A", "wk", "0", "02:00:00"), ("N", "sat", "0", "01:30:00"))
    start = chicago(NEXT, 1, 25)

    rows = infer(schedule, journey(start, "8001"), positions=naming(start, "8001", "N", "25:30:00"))

    assert rows == [("22", 0, 24, 1, 1, 0, 0)]


def test_the_night_the_clocks_go_back_counts_times_from_noon_minus_12_hours(
    infer: Infer,
) -> None:
    # Clocks go back at 2 a.m. on 1 November 2026, so GTFS counts that date's
    # times from 1 a.m. daylight time, which is 06:00 UTC, and 02:50:00 is 08:50 UTC.
    halloween = date(2026, 10, 31)
    schedule = gtfs(("N", "sat", "0", "02:50:00"))
    start = datetime(2026, 11, 1, 8, 50, tzinfo=UTC)
    bus = journey(start, "8001", day=halloween)
    named = naming(start, "8001", "N", "02:50:00", start_date=date(2026, 11, 1))

    rows = infer(schedule, bus, positions=named, day=halloween)

    assert rows == [("22", 0, 24, 1, 1, 0, 0)]


def test_the_next_date_may_use_another_gtfs_version(infer: Infer) -> None:
    rows = infer(
        gtfs(("A", "wk", "0", "23:00:00")),
        next_version=OTHER_VERSION,
        next_schedule=gtfs(("N", "sat", "0", "00:30:00")),
    )

    assert rows == [("22", 0, 21, 1, 0, 0, 0), ("22", 0, 24, 1, 0, 0, 0)]


def test_only_trips_of_the_services_running_that_day_are_scheduled(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("S", "sun", "0", "08:05:00"))

    rows = infer(schedule)

    assert rows == [("22", 0, 6, 1, 0, 0, 0)]


def test_a_trip_starts_at_its_lowest_stop_sequence_by_number(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "09:05:00"))
    # By text, sequence 10 would come first and put the start in the 6 a.m. block.
    schedule["stop_times"] = [
        ("A", "2", "09:05:00", "09:05:00"),
        ("A", "10", "08:55:00", "08:55:00"),
    ]

    rows = infer(schedule)

    assert rows == [("22", 0, 9, 1, 0, 0, 0)]


def test_fragments_and_trips_the_date_doesnt_start_see_nothing_and_are_logged(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    # L runs on the next date at 4 a.m., after this service date has ended.
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("L", "sat", "0", "04:00:00"))
    fragment, late = chicago(DAY, 8), chicago(NEXT, 4)

    rows = infer(
        schedule,
        journey(fragment, "8001", stops=MIN_TIMED_STOPS - 1),
        journey(late, "8003"),
        positions=[
            *naming(fragment, "8001", "A", "08:05:00"),
            *naming(late, "8003", "L", "04:00:00", start_date=NEXT),
        ],
    )

    assert rows == [("22", 0, 6, 1, 0, 0, 0)]
    assert (
        "1 scheduled bus trips matched only by journeys with a time at fewer than 5 stops, "
        "0 trips seen that the date's schedule doesn't run, and 1 seen that start outside the "
        "service date"
    ) in caplog.text


def test_a_seen_trip_of_a_service_not_running_that_day_is_unscheduled(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("S", "sun", "0", "09:05:00"))
    start = chicago(DAY, 8, 50)

    rows = infer(
        schedule,
        journey(start, "8001"),
        positions=naming(start, "8001", "S", "09:05:00"),
        updates=[cancelled("S", "09:05:00")],
    )

    assert rows == [("22", 0, 6, 1, 0, 0, 0), ("22", 0, 9, 0, 0, 0, 1)]


def test_an_unscheduled_trip_stays_out_of_the_logged_share(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("S", "sun", "0", "08:05:00"))
    start = chicago(DAY, 8)

    infer(schedule, journey(start, "8001"), positions=naming(start, "8001", "S", "08:05:00"))

    assert "0 of 1 scheduled bus trips seen and 0 cancelled" in caplog.text
    assert "1 trips seen that the date's schedule doesn't run" in caplog.text


def test_a_fragment_of_an_unscheduled_trip_counts_nowhere(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("S", "sun", "0", "08:05:00"))
    start = chicago(DAY, 8)

    rows = infer(
        schedule,
        journey(start, "8001", stops=MIN_TIMED_STOPS - 1),
        positions=naming(start, "8001", "S", "08:05:00"),
    )

    assert rows == [("22", 0, 6, 1, 0, 0, 0)]


def test_an_unscheduled_trip_after_midnight_counts_in_the_last_block(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("S", "sun", "0", "01:30:00"))
    start = chicago(NEXT, 1, 25)

    rows = infer(schedule, journey(start, "8001"), positions=naming(start, "8001", "S", "25:30:00"))

    assert rows == [("22", 0, 6, 1, 0, 0, 0), ("22", 0, 24, 0, 0, 0, 1)]


def test_a_trip_named_by_its_short_number_is_seen(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    schedule = numbered(gtfs(("A", "wk", "0", "08:05:00")), {"A": "1010"})
    start = chicago(DAY, 8)
    named = naming(start, "8001", "1010", "08:05:00")

    rows = infer(schedule, journey(start, "8001"), positions=named)

    assert rows == [("22", 0, 6, 1, 1, 0, 0)]
    assert (
        "1 of 1 bus journeys matched to a GTFS trip from 2 vehicle position files, "
        "1 of them by a short number"
    ) in caplog.text


def test_a_short_number_means_the_trip_that_runs_on_its_date(infer: Infer) -> None:
    trips = gtfs(("A", "wk", "0", "08:05:00"), ("Z", "old", "0", "12:05:00"))
    schedule = numbered(trips, {"A": "1010", "Z": "1010"})
    start = chicago(DAY, 8)
    named = naming(start, "8001", "1010", "08:05:00")

    rows = infer(schedule, journey(start, "8001"), positions=named)

    assert rows == [("22", 0, 6, 1, 1, 0, 0)]


def test_a_short_number_two_trips_of_the_date_share_names_neither(infer: Infer) -> None:
    trips = gtfs(("A", "wk", "0", "08:05:00"), ("B", "wk", "0", "08:20:00"))
    schedule = numbered(trips, {"A": "1010", "B": "1010"})
    start = chicago(DAY, 8)
    named = naming(start, "8001", "1010", "08:05:00")

    rows = infer(
        schedule,
        journey(start, "8001"),
        positions=named,
        updates=[cancelled("1010", "08:05:00")],
    )

    assert rows == [("22", 0, 6, 2, 0, 0, 0)]


def test_a_short_number_of_a_trip_not_running_that_day_names_none(infer: Infer) -> None:
    trips = gtfs(("A", "wk", "0", "08:05:00"), ("S", "sun", "0", "08:05:00"))
    schedule = numbered(trips, {"S": "1010"})
    start = chicago(DAY, 8)
    named = naming(start, "8001", "1010", "08:05:00")

    rows = infer(schedule, journey(start, "8001"), positions=named)

    assert rows == [("22", 0, 6, 1, 0, 0, 0)]


def test_a_short_number_after_midnight_means_the_next_dates_trip(infer: Infer) -> None:
    trips = gtfs(("A", "wk", "0", "01:30:00"), ("N", "sat", "0", "01:30:00"))
    schedule = numbered(trips, {"A": "1010", "N": "1010"})
    start = chicago(NEXT, 1, 25)
    named = naming(start, "8001", "1010", "25:30:00")

    rows = infer(schedule, journey(start, "8001"), positions=named)

    assert rows == [("22", 0, 24, 1, 1, 0, 0)]


def test_a_short_number_is_not_looked_up_on_a_date_of_another_gtfs_version(infer: Infer) -> None:
    schedule = numbered(gtfs(("N", "sat", "0", "01:30:00")), {"N": "1010"})
    start = chicago(NEXT, 1, 25)
    named = naming(start, "8001", "1010", "25:30:00")

    rows = infer(
        schedule,
        journey(start, "8001"),
        positions=named,
        next_version=OTHER_VERSION,
        next_schedule=schedule,
    )

    assert rows == [("22", 0, 24, 1, 0, 0, 0)]


def test_a_full_id_is_never_read_as_another_trips_short_number(infer: Infer) -> None:
    trips = gtfs(("A", "wk", "0", "08:05:00"), ("B", "wk", "0", "12:05:00"))
    schedule = numbered(trips, {"B": "A"})
    start = chicago(DAY, 8)

    rows = infer(
        schedule,
        journey(start, "8001"),
        positions=naming(start, "8001", "A", "08:05:00"),
        updates=[cancelled("A", "08:05:00")],
    )

    assert rows == [("22", 0, 6, 1, 1, 0, 0), ("22", 0, 12, 1, 0, 0, 0)]


def test_a_journey_named_by_both_forms_counts_them_together(infer: Infer) -> None:
    trips = gtfs(("A", "wk", "0", "08:05:00"), ("B", "wk", "0", "08:20:00"))
    schedule = numbered(trips, {"A": "1010"})
    start = chicago(DAY, 8)
    by_number = naming(start, "8001", "1010", "08:05:00")
    by_id = naming(start + timedelta(seconds=30), "8001", "A", "08:05:00")
    before = naming(start, "8001", "B", "08:20:00")

    # Two positions name another trip, two name this one by number and one by ID.
    rows = infer(
        schedule,
        journey(start, "8001"),
        positions=[*before[:2], *by_number[2:], *by_id[2:3]],
    )

    assert rows == [("22", 0, 6, 2, 1, 0, 0)]


def test_cancellations_by_short_number_count(infer: Infer) -> None:
    trips = gtfs(("B", "wk", "0", "08:20:00"), ("C", "wk", "0", "09:20:00"))
    schedule = numbered(trips, {"B": "1010", "C": "2010"})

    rows = infer(
        schedule, updates=[cancelled("1010", "08:20:00"), modified("2010", chicago(DAY, 8))]
    )

    assert rows == [("22", 0, 6, 1, 0, 1, 0), ("22", 0, 9, 1, 0, 1, 0)]


def test_a_trip_cancelled_under_its_own_id_and_not_seen_is_cancelled(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("B", "wk", "0", "08:20:00"))
    start = chicago(DAY, 8)

    rows = infer(
        schedule,
        journey(start, "8001"),
        positions=naming(start, "8001", "A", "08:05:00"),
        updates=[cancelled("B", "08:20:00")],
    )

    assert rows == [("22", 0, 6, 2, 1, 1, 0)]


def test_a_cancelled_trip_that_was_seen_counts_as_seen(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"))
    start = chicago(DAY, 8)

    rows = infer(
        schedule,
        journey(start, "8001"),
        positions=naming(start, "8001", "A", "08:05:00"),
        updates=[cancelled("A", "08:05:00")],
    )

    assert rows == [("22", 0, 6, 1, 1, 0, 0)]


def test_a_cancellation_of_the_same_trip_on_another_date_cancels_nothing(infer: Infer) -> None:
    schedule = gtfs(("B", "wk", "0", "08:20:00"))

    rows = infer(schedule, updates=[cancelled("B", "08:20:00", start_date=NEXT)])

    assert rows == [("22", 0, 6, 1, 0, 0, 0)]


def test_a_cancellation_past_24_00_cancels_the_next_dates_trip_before_3_am(infer: Infer) -> None:
    schedule = gtfs(("N", "sat", "0", "01:30:00"))

    rows = infer(schedule, updates=[cancelled("N", "25:30:00")])

    assert rows == [("22", 0, 24, 1, 0, 1, 0)]


def test_a_cancellation_in_the_next_collection_dates_trip_updates_counts(infer: Infer) -> None:
    schedule = gtfs(("N", "sat", "0", "01:30:00"))

    rows = infer(schedule, next_updates=[cancelled("N", "25:30:00")])

    assert rows == [("22", 0, 24, 1, 0, 1, 0)]


@pytest.mark.parametrize(
    ("marked_at", "expected"),
    [
        (chicago(DAY, 2, 59), 0),
        (chicago(DAY, 3), 1),
        (chicago(NEXT, 2, 59), 1),
        (chicago(NEXT, 3), 0),
    ],
)
def test_a_modification_cancels_the_dates_trip_only_when_marked_within_the_date(
    infer: Infer, marked_at: datetime, expected: int
) -> None:
    schedule = gtfs(("B", "wk", "0", "08:20:00"))

    rows = infer(schedule, updates=[modified("B", marked_at)])

    assert rows == [("22", 0, 6, 1, 0, expected, 0)]


def test_a_modification_marked_only_scheduled_cancels_nothing(infer: Infer) -> None:
    schedule = gtfs(("B", "wk", "0", "08:20:00"))

    rows = infer(schedule, updates=[modified("B", chicago(DAY, 8), relationship="SCHEDULED")])

    assert rows == [("22", 0, 6, 1, 0, 0, 0)]


def test_the_share_leaves_out_cancelled_trips_and_the_kinds_of_mark_are_logged(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    schedule = gtfs(
        ("A", "wk", "0", "08:05:00"), ("B", "wk", "0", "08:20:00"), ("C", "wk", "0", "08:40:00")
    )
    start = chicago(DAY, 8)

    infer(
        schedule,
        journey(start, "8001"),
        positions=naming(start, "8001", "A", "08:05:00"),
        updates=[
            cancelled("A", "08:05:00"),
            cancelled("B", "08:20:00"),
            modified("C", chicago(DAY, 8, 30)),
        ],
    )

    assert (
        "service date 2026-11-27: 1 of 3 scheduled bus trips seen and 2 cancelled, "
        "so 100.0% of those not cancelled were seen"
    ) in caplog.text
    assert (
        "1 scheduled bus trips cancelled under their own trip ID and 1 through a trip "
        "modification, and 1 marked cancelled but seen"
    ) in caplog.text


def test_a_date_whose_trips_were_all_cancelled_logs_no_share(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    schedule = gtfs(("B", "wk", "0", "08:20:00"))

    infer(schedule, updates=[cancelled("B", "08:20:00")])

    assert "all 1 scheduled bus trips were cancelled, so no share" in caplog.text


def test_a_missing_trip_updates_file_fails_the_coverage_alone(
    store: LocalStore,
    work_dir: Path,
    put_pings: Callable[..., None],
    put_positions: Callable[..., None],
    put_trip_updates: Callable[..., None],
    put_patterns: Callable[..., None],
    put_service_dates: Callable[..., None],
    put_gtfs: Callable[..., None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    put_pings(DAY, *journey(chicago(DAY, 8), "8001"))
    put_pings(NEXT)
    for day in (DAY, NEXT):
        put_positions(day)
    put_trip_updates(DAY)
    put_patterns(DAY, *STOPS)
    put_service_dates([(DAY, VERSION), (NEXT, VERSION)], {DAY: ["wk"], NEXT: ["sat"]})
    put_gtfs(VERSION, **gtfs(("A", "wk", "0", "08:05:00")))
    outputs: list[Output[GatheredBusDay]] = [
        BusEventOutput(store, "0.0.0"),
        BusTripCoverageOutput(store, "0.0.0"),
    ]

    inferred = DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), outputs)]).infer(
        DAY
    )

    assert not inferred
    assert store.exists(event_key(Mode.BUS, DAY))
    assert not store.exists(trip_coverage_key(Mode.BUS, DAY))
    missing = compacted_key(Feed.GTFSRT_TRIP_UPDATES, NEXT)
    assert (
        f"could not write bus trip coverage for service date 2026-11-27: {missing}" in caplog.text
    )


def test_the_days_share_of_scheduled_trips_seen_is_logged(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("B", "wk", "0", "08:20:00"))
    start = chicago(DAY, 8)

    infer(schedule, journey(start, "8001"), positions=naming(start, "8001", "A", "08:05:00"))

    assert (
        "service date 2026-11-27: 1 of 2 scheduled bus trips seen and 0 cancelled, "
        "so 50.0% of those not cancelled were seen"
    ) in caplog.text


def test_a_trip_whose_start_cant_be_read_fails_the_output(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    schedule = gtfs(("A", "wk", "0", "8h05"))

    assert infer(schedule) is None
    assert f"GTFS version {VERSION} has 1 bus trips with no stop time" in caplog.text


def test_a_map_written_before_it_listed_services_fails_the_output(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    put_pings: Callable[..., None],
    put_positions: Callable[..., None],
    put_trip_updates: Callable[..., None],
    put_service_dates: Callable[..., None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    for day in (DAY, NEXT):
        put_pings(day)
        put_positions(day)
        put_trip_updates(day)
    put_service_dates([(DAY, VERSION)])
    old_map = tmp_path / "old_map.parquet"
    duckdb.execute(
        f"COPY (SELECT DATE '2026-11-27' AS service_date, '{VERSION}' AS static_version) "
        f"TO {quote(str(old_map))} (FORMAT parquet)"
    )
    store.put(SERVICE_DATES_KEY, old_map.read_bytes())
    output = BusTripCoverageOutput(store, "0.0.0")

    assert not DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), [output])]).infer(
        DAY
    )

    assert "lacks service_ids, so the GTFS fetch must rebuild it" in caplog.text
