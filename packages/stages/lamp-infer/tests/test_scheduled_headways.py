from collections.abc import Callable, Iterator, Sequence
from datetime import date, timedelta
from pathlib import Path

import duckdb
import lamp_duck
import pytest
from lamp_infer.gtfs_times import gtfs_day_start
from lamp_infer.inputs import InputFiles
from lamp_infer.scheduled_headways import (
    BUS_SCHEDULED,
    RAIL_SCHEDULED,
    ScheduledHeadwayCounts,
    ScheduledHeadwaySource,
    add_scheduled_headways,
)
from lamp_schemas import SERVICE_DATES_KEY
from lamp_storage import LocalStore

BEFORE = date(2026, 12, 17)
DAY = date(2026, 12, 18)
NEXT = date(2026, 12, 19)
VERSION = "a" * 64
OTHER_VERSION = "b" * 64
ROUTES = [("22", "3"), ("36", "3"), ("Red", "1"), ("P", "1")]

# A trip as its trip_id, route, service, direction and stop times, each a stop and a time.
Trip = tuple[str, str, str, str, Sequence[tuple[str, str]]]
# A matched stop time as its trip, the date the schedule runs it, its stop and its time.
Matched = tuple[str, date, str, str]
Headways = Callable[..., list[int | None]]


def gtfs(*trips: Trip) -> dict[str, list[tuple[str, ...]]]:
    return {
        "routes": list(ROUTES),
        "trips": [
            (route, direction, "", trip_id, service)
            for trip_id, route, service, direction, _ in trips
        ],
        "stop_times": [
            (trip_id, str(sequence), time, time, stop)
            for trip_id, _, _, _, calls in trips
            for sequence, (stop, time) in enumerate(calls, start=1)
        ],
    }


def bus(trip_id: str, time: str, route: str = "22", direction: str = "0") -> Trip:
    """A weekday bus with one stop, S."""
    return (trip_id, route, "wk", direction, [("S", time)])


def train(trip_id: str, time: str, route: str = "Red", service: str = "wk") -> Trip:
    """A train with one platform, S."""
    return (trip_id, route, service, "0", [("S", time)])


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    with lamp_duck.connect(tmp_path, 256) as made:
        yield made


@pytest.fixture
def counted() -> list[ScheduledHeadwayCounts]:
    """The counts each call to headways returned."""
    return []


@pytest.fixture
def headways(
    connection: duckdb.DuckDBPyConnection,
    store: LocalStore,
    tmp_path: Path,
    put_gtfs: Callable[..., None],
    put_service_dates: Callable[..., None],
    counted: list[ScheduledHeadwayCounts],
) -> Headways:
    """The scheduled headway of each matched stop time, in the order given.

    BEFORE, DAY and NEXT all use VERSION and run the weekday service, unless given.
    """

    def run(
        source: ScheduledHeadwaySource,
        versions: dict[str, Sequence[Trip]],
        *matched: Matched,
        mapped: Sequence[tuple[date, str]] = ((BEFORE, VERSION), (DAY, VERSION), (NEXT, VERSION)),
    ) -> list[int | None]:
        put_service_dates(mapped, {day: ["wk"] for day, _ in mapped})
        for version, trips in versions.items():
            put_gtfs(version, **gtfs(*trips))
        connection.execute(
            f"CREATE TABLE {source.stop_times_table} "
            "(place INTEGER, trip_id VARCHAR, gtfs_date DATE, stop_id VARCHAR, "
            "scheduled_arrival TIMESTAMPTZ)"
        )
        for place, (trip_id, day, stop, time) in enumerate(matched):
            hours, minutes, seconds = (int(part) for part in time.split(":"))
            due = timedelta(hours=hours, minutes=minutes, seconds=seconds)
            connection.execute(
                f"INSERT INTO {source.stop_times_table} "
                f"SELECT ?, ?, ?, ?, {gtfs_day_start(f"DATE '{day}'")} + ?",
                [place, trip_id, day, stop, due],
            )
        folder = tmp_path / "downloads"
        folder.mkdir()
        files = InputFiles(store, connection, folder)
        service_dates = files.download(SERVICE_DATES_KEY)
        counted.append(add_scheduled_headways(connection, files, service_dates, DAY, source))
        # The table name is a constant, so nothing is injected.
        rows = connection.execute(
            f"SELECT scheduled_headway_seconds FROM {source.stop_times_table} ORDER BY place"  # noqa: S608
        ).fetchall()
        return [row[0] for row in rows]

    return run


def test_a_bus_follows_the_bus_due_before_it_whether_or_not_that_one_was_matched(
    headways: Headways,
) -> None:
    trips = [bus("A", "08:00:00"), bus("unseen", "08:10:00"), bus("B", "08:12:00")]

    found = headways(
        BUS_SCHEDULED,
        {VERSION: trips},
        ("A", DAY, "S", "08:00:00"),
        ("B", DAY, "S", "08:12:00"),
    )

    assert found == [None, 120]


def test_buses_of_another_route_or_direction_are_not_followed(headways: Headways) -> None:
    trips = [
        bus("A", "08:00:00"),
        bus("other way", "08:05:00", direction="1"),
        bus("other route", "08:06:00", route="36"),
        bus("B", "08:10:00"),
    ]

    assert headways(BUS_SCHEDULED, {VERSION: trips}, ("B", DAY, "S", "08:10:00")) == [600]


def test_a_bus_after_midnight_follows_the_last_bus_of_the_evening(headways: Headways) -> None:
    # The schedule lists the later bus on NEXT, though its service date is DAY.
    trips = [bus("evening", "23:50:00"), bus("night", "00:20:00")]

    assert headways(BUS_SCHEDULED, {VERSION: trips}, ("night", NEXT, "S", "00:20:00")) == [1800]


def test_a_bus_does_not_follow_one_of_the_service_date_before(headways: Headways) -> None:
    # A bus that starts at 02:50 belongs to the service date before.
    trips = [bus("night", "02:50:00"), bus("first", "03:10:00"), bus("second", "03:30:00")]

    found = headways(
        BUS_SCHEDULED,
        {VERSION: trips},
        ("first", DAY, "S", "03:10:00"),
        ("second", DAY, "S", "03:30:00"),
    )

    assert found == [None, 1200]


def test_a_train_after_midnight_follows_one_the_date_before_lists_past_24_00(
    headways: Headways,
) -> None:
    trips = [train("late", "24:05:00"), train("early", "00:15:00")]

    assert headways(RAIL_SCHEDULED, {VERSION: trips}, ("early", DAY, "S", "00:15:00")) == [600]


def test_a_late_train_of_the_date_before_keeps_its_scheduled_headway(headways: Headways) -> None:
    trips = [train("A", "23:40:00"), train("B", "23:52:00")]

    assert headways(RAIL_SCHEDULED, {VERSION: trips}, ("B", BEFORE, "S", "23:52:00")) == [720]


def test_dates_on_different_versions_are_read_from_their_own(headways: Headways) -> None:
    versions = {
        OTHER_VERSION: [train("old", "24:05:00")],
        VERSION: [train("old", "20:00:00"), train("new", "00:15:00")],
    }

    found = headways(
        RAIL_SCHEDULED,
        versions,
        ("new", DAY, "S", "00:15:00"),
        mapped=[(BEFORE, OTHER_VERSION), (DAY, VERSION)],
    )

    assert found == [600]


@pytest.mark.parametrize(("time", "expected"), [("06:00:00", 3600), ("06:00:01", None)])
def test_a_train_over_an_hour_after_the_train_before_follows_a_break(
    headways: Headways, time: str, expected: int | None
) -> None:
    trips = [train("A", "05:00:00"), train("B", time)]

    assert headways(RAIL_SCHEDULED, {VERSION: trips}, ("B", DAY, "S", time)) == [expected]


def test_trains_of_other_lines_at_the_platform_are_not_followed(headways: Headways) -> None:
    trips = [train("A", "08:00:00"), train("other", "08:05:00", route="P"), train("B", "08:10:00")]

    assert headways(RAIL_SCHEDULED, {VERSION: trips}, ("B", DAY, "S", "08:10:00")) == [600]


def test_a_trip_the_schedule_does_not_run_that_date_has_no_headway_and_gives_none(
    headways: Headways, counted: list[ScheduledHeadwayCounts]
) -> None:
    trips = [
        train("A", "08:00:00"),
        train("not run", "08:05:00", service="sat"),
        train("B", "08:10:00"),
    ]

    found = headways(
        RAIL_SCHEDULED,
        {VERSION: trips},
        ("A", DAY, "S", "08:00:00"),
        ("not run", DAY, "S", "08:05:00"),
        ("B", DAY, "S", "08:10:00"),
    )

    assert found == [None, None, 600]
    assert counted == [ScheduledHeadwayCounts(3, 1, 1, 1)]


def test_a_date_with_no_schedule_has_no_headways(headways: Headways) -> None:
    assert headways(BUS_SCHEDULED, {}, ("A", DAY, "S", "08:00:00"), mapped=[]) == [None]
