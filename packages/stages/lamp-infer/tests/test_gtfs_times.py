from datetime import date

import duckdb
import pytest
from lamp_duck import quote
from lamp_infer.gtfs_times import gtfs_service_date, service_date_seconds

ELEVEN_PM = 23 * 3600
HALF_PAST_MIDNIGHT_NEXT_DAY = 24 * 3600 + 1800


def service_date(start_date: str | None, start_time: str | None, first_seconds: int) -> date | None:
    values = ", ".join(
        "NULL" if value is None else quote(value) for value in (start_date, start_time)
    )
    query = (
        f"SELECT {gtfs_service_date('d', 't', 'f')} "  # noqa: S608
        f"FROM (SELECT {values}, {first_seconds}) AS x(d, t, f)"
    )
    with duckdb.connect() as connection:
        row = connection.execute(query).fetchone()
    assert row is not None
    value = row[0]
    assert value is None or isinstance(value, date)
    return value


def test_a_trip_runs_on_its_start_date() -> None:
    assert service_date("20261211", "08:00:00", 8 * 3600) == date(2026, 12, 11)


def test_a_start_past_24_00_for_a_trip_the_schedule_starts_before_midnight_runs_the_next_day() -> (
    None
):
    assert service_date("20261211", "24:02:00", 120) == date(2026, 12, 12)


def test_a_start_past_24_00_that_the_schedule_also_writes_past_24_00_keeps_its_start_date() -> None:
    assert service_date("20261211", "24:30:00", HALF_PAST_MIDNIGHT_NEXT_DAY) == date(2026, 12, 11)


@pytest.mark.parametrize("start_time", [None, "late"])
def test_an_unreadable_start_time_keeps_the_start_date(start_time: str | None) -> None:
    assert service_date("20261211", start_time, ELEVEN_PM) == date(2026, 12, 11)


@pytest.mark.parametrize("start_date", [None, "2026-12-11"])
def test_an_unreadable_start_date_gives_no_date(start_date: str | None) -> None:
    assert service_date(start_date, "08:00:00", 8 * 3600) is None


@pytest.mark.parametrize(
    ("day", "instant", "seconds"),
    [
        (date(2026, 12, 11), "2026-12-11 14:00:00+00", 8 * 3600),
        (date(2026, 12, 11), "2026-12-12 06:02:00+00", 24 * 3600 + 120),
        (date(2026, 12, 11), "2026-12-11 05:55:00+00", -300),
        (date(2026, 11, 1), "2026-11-01 18:00:00+00", 12 * 3600),
    ],
    ids=["in the morning", "past midnight", "the night before", "noon on a day clocks change"],
)
def test_an_instant_counts_from_the_start_of_the_service_date(
    day: date, instant: str, seconds: int
) -> None:
    counted = service_date_seconds(day, f"TIMESTAMPTZ '{instant}'")
    with duckdb.connect() as connection:
        assert connection.execute(f"SELECT {counted}").fetchone() == (seconds,)
