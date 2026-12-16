import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_duck import quote
from lamp_infer.bus_day import BusGathering
from lamp_infer.day import DayInference, ModeWork, Workspace
from lamp_infer.trip_coverage import TripCoverageOutput
from lamp_schemas import SERVICE_DATES_KEY, Mode, trip_coverage_key
from lamp_storage import LocalStore

DAY = date(2026, 11, 27)
NEXT = date(2026, 11, 28)
VERSION = "ddbf306e" + "0" * 56
OTHER_VERSION = "f" * 64
NORTH_PID = 501
SOUTH_PID = 502
# A pattern whose direction GTFS doesn't name for route 22.
EAST_PID = 503
STOP_COUNT = 6
STOP_FEET = 1000

Row = dict[str, object]
Gtfs = dict[str, list[tuple[str | None, ...]]]
CoverageRow = tuple[str | None, int | None, int, int, int, int]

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
    *pattern(EAST_PID, "Eastbound"),
]


def gtfs(*trips: tuple[str, str, str, str]) -> Gtfs:
    """Route 22's GTFS, with each trip given as its ID, service, direction_id and start time."""
    return {
        "routes": [("22", "3"), ("Red", "1")],
        "stops": [(f"S{seq}",) for seq in range(1, STOP_COUNT + 1)],
        "trips": [
            ("22", direction, "North" if direction == "0" else "South", trip_id, service)
            for trip_id, service, direction, _ in trips
        ],
        "stop_times": [(trip_id, "1", start, start) for trip_id, _, _, start in trips],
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
) -> Callable[..., list[CoverageRow] | None]:
    """Infer DAY and return its coverage rows, or None when the output failed.

    Each row is route, direction, block start hour, scheduled trips, observed
    journeys and seen trips.
    """

    def run(
        schedule: Gtfs,
        *journeys: list[Row],
        services: Mapping[date, Sequence[str]] | None = None,
        next_version: str = VERSION,
        next_schedule: Gtfs | None = None,
        day: date = DAY,
    ) -> list[CoverageRow] | None:
        following = day + timedelta(days=1)
        put_pings(day, *[ping for pings in journeys for ping in pings])
        put_pings(following)
        put_positions(day)
        put_positions(following)
        put_patterns(day, *STOPS)
        running = {day: ["wk"], following: ["sat"]} if services is None else services
        put_service_dates([(day, VERSION), (following, next_version)], running)
        put_gtfs(VERSION, **schedule)
        if next_schedule is not None:
            put_gtfs(next_version, **next_schedule)
        output = TripCoverageOutput(store, "0.0.0")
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
        "route_id, direction_id, block_start_hour, scheduled_trips, observed_journeys, seen_trips"
    )
    return duckdb.read_parquet(str(path)).select(columns).fetchall()


Infer = Callable[..., list[CoverageRow] | None]


def test_a_block_counts_its_scheduled_trips_and_the_journeys_starting_in_it(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("B", "wk", "0", "08:20:00"))

    rows = infer(schedule, journey(chicago(DAY, 8), "8001"))

    assert rows == [("22", 0, 6, 2, 1, 1)]


def test_extra_journeys_never_count_for_more_trips_than_were_scheduled(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"))

    rows = infer(schedule, journey(chicago(DAY, 8), "8001"), journey(chicago(DAY, 8, 30), "8002"))

    assert rows == [("22", 0, 6, 1, 2, 1)]


def test_each_direction_and_block_is_counted_apart(infer: Infer) -> None:
    schedule = gtfs(
        ("A", "wk", "0", "08:05:00"), ("B", "wk", "1", "08:05:00"), ("C", "wk", "0", "17:00:00")
    )

    rows = infer(
        schedule,
        journey(chicago(DAY, 8), "8001"),
        journey(chicago(DAY, 8), "8002", pid=SOUTH_PID),
    )

    assert rows == [("22", 0, 6, 1, 1, 1), ("22", 0, 15, 1, 0, 0), ("22", 1, 6, 1, 1, 1)]


def test_the_night_after_takes_the_next_dates_trips_before_3_am(infer: Infer) -> None:
    # This date's own trip before 3 a.m. belongs to the night before.
    schedule = gtfs(("A", "wk", "0", "02:00:00"), ("N", "sat", "0", "01:30:00"))

    rows = infer(schedule, journey(chicago(NEXT, 1, 25), "8001"))

    assert rows == [("22", 0, 24, 1, 1, 1)]


def test_the_night_the_clocks_go_back_counts_times_from_noon_minus_12_hours(
    infer: Infer,
) -> None:
    # Clocks go back at 2 a.m. on 1 November 2026, so GTFS counts that date's
    # times from 1 a.m. daylight time, which is 06:00 UTC, and 02:50:00 is 08:50 UTC.
    halloween = date(2026, 10, 31)
    schedule = gtfs(("N", "sat", "0", "02:50:00"))
    bus = journey(datetime(2026, 11, 1, 8, 50, tzinfo=UTC), "8001", day=halloween)

    rows = infer(schedule, bus, day=halloween)

    assert rows == [("22", 0, 24, 1, 1, 1)]


def test_the_next_date_may_use_another_gtfs_version(infer: Infer) -> None:
    rows = infer(
        gtfs(("A", "wk", "0", "23:00:00")),
        next_version=OTHER_VERSION,
        next_schedule=gtfs(("N", "sat", "0", "00:30:00")),
    )

    assert rows == [("22", 0, 21, 1, 0, 0), ("22", 0, 24, 1, 0, 0)]


def test_only_trips_of_the_services_running_that_day_are_scheduled(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("S", "sun", "0", "08:05:00"))

    rows = infer(schedule)

    assert rows == [("22", 0, 6, 1, 0, 0)]


def test_a_trip_starts_at_its_lowest_stop_sequence_by_number(infer: Infer) -> None:
    schedule = gtfs(("A", "wk", "0", "09:05:00"))
    # By text, sequence 10 would come first and put the start in the 6 a.m. block.
    schedule["stop_times"] = [
        ("A", "2", "09:05:00", "09:05:00"),
        ("A", "10", "08:55:00", "08:55:00"),
    ]

    rows = infer(schedule)

    assert rows == [("22", 0, 9, 1, 0, 0)]


def test_fragments_unknown_directions_and_starts_outside_the_date_are_left_out(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    schedule = gtfs(("A", "wk", "0", "08:05:00"))

    rows = infer(
        schedule,
        journey(chicago(DAY, 8), "8001", stops=4),
        journey(chicago(DAY, 8), "8002", pid=EAST_PID),
        journey(chicago(NEXT, 4), "8003"),
    )

    assert rows == [("22", 0, 6, 1, 0, 0)]
    assert (
        "0 bus journeys counted for trip coverage, 1 left out with no route or direction, "
        "1 with a time at fewer than 5 stops and 1 starting outside the date"
    ) in caplog.text


def test_the_days_share_of_scheduled_trips_seen_is_logged(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    schedule = gtfs(("A", "wk", "0", "08:05:00"), ("B", "wk", "0", "08:20:00"))

    infer(schedule, journey(chicago(DAY, 8), "8001"))

    assert "service date 2026-11-27: 1 of 2 scheduled bus trips seen (50.0%)" in caplog.text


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
    put_service_dates: Callable[..., None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    for day in (DAY, NEXT):
        put_pings(day)
        put_positions(day)
    put_service_dates([(DAY, VERSION)])
    old_map = tmp_path / "old_map.parquet"
    duckdb.execute(
        f"COPY (SELECT DATE '2026-11-27' AS service_date, '{VERSION}' AS static_version) "
        f"TO {quote(str(old_map))} (FORMAT parquet)"
    )
    store.put(SERVICE_DATES_KEY, old_map.read_bytes())
    output = TripCoverageOutput(store, "0.0.0")

    assert not DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), [output])]).infer(
        DAY
    )

    assert "lacks service_ids, so the GTFS fetch must rebuild it" in caplog.text
