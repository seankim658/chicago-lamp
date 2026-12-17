import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_publish.coverage import CoverageReader, FeedCoverage, scheduled_polls, service_hours
from lamp_schemas import Feed, Mode, coverage_key
from lamp_storage import LocalStore, ObjectNotFoundError

DAY = date(2026, 12, 12)
# 3 a.m. on 12 December in Chicago, when the bus service date starts.
BUS_START = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
# Midnight on 12 December in Chicago, when the rail service date starts.
RAIL_START = datetime(2026, 12, 12, 6, 0, tzinfo=UTC)
FULL_DAY_30_S = 2880
FULL_DAY_60_S = 1440


@dataclass(frozen=True)
class Row:
    feed: Feed
    poll_time: datetime
    call_index: int = 0
    attempt: int = 1
    status: str = "ok"
    vehicles: int | None = 10


def every_poll(feed: Feed, start: datetime, interval: timedelta, count: int) -> list[Row]:
    """One ok call listing vehicles for each of count polls from start."""
    return [Row(feed, start + index * interval) for index in range(count)]


def write_logs(store: LocalStore, rows: Sequence[Row], days: Sequence[date]) -> None:
    """Write each collection date's coverage log, with the rows polled on it in Chicago."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE log (feed VARCHAR, poll_time_utc TIMESTAMPTZ, call_index BIGINT, "
        "attempt BIGINT, status VARCHAR, vehicle_count BIGINT)"
    )
    if rows:
        connection.executemany(
            "INSERT INTO log VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    row.feed.value,
                    row.poll_time,
                    row.call_index,
                    row.attempt,
                    row.status,
                    row.vehicles,
                )
                for row in rows
            ],
        )
    for day in days:
        connection.execute(
            "CREATE OR REPLACE TABLE one_day AS SELECT * FROM log "
            "WHERE timezone('America/Chicago', poll_time_utc)::DATE = ?",
            [day],
        )
        store.put(coverage_key(day), _parquet_bytes(connection))
    connection.close()


def _parquet_bytes(connection: duckdb.DuckDBPyConnection) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "log.parquet"
        connection.execute(f"COPY one_day TO '{path}' (FORMAT parquet)")
        return path.read_bytes()


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "private")


def bus_coverage(store: LocalStore) -> dict[Feed, FeedCoverage]:
    return {feed.feed: feed for feed in CoverageReader(store).coverage(Mode.BUS, DAY)}


def test_a_bus_date_runs_from_3_am_to_3_am_in_chicago() -> None:
    assert service_hours(Mode.BUS, DAY) == (BUS_START, BUS_START + timedelta(days=1))


def test_a_rail_date_runs_from_midnight_to_midnight_in_chicago() -> None:
    assert service_hours(Mode.RAIL, DAY) == (RAIL_START, RAIL_START + timedelta(days=1))


def test_the_bus_date_before_the_clocks_go_back_has_25_hours_of_polls() -> None:
    # The clocks go back at 2 a.m. on 1 November, within the bus date of 31 October.
    start, end = service_hours(Mode.BUS, date(2026, 10, 31))

    assert len(scheduled_polls(start, end, timedelta(seconds=30))) == 25 * 120


def test_the_rail_date_when_the_clocks_go_back_has_25_hours_of_polls() -> None:
    start, end = service_hours(Mode.RAIL, date(2026, 11, 1))

    assert len(scheduled_polls(start, end, timedelta(seconds=30))) == 25 * 120


def test_the_bus_date_when_the_clocks_go_back_has_24_hours_of_polls() -> None:
    start, end = service_hours(Mode.BUS, date(2026, 11, 1))

    assert len(scheduled_polls(start, end, timedelta(seconds=30))) == 24 * 120


def test_a_date_when_the_clocks_go_forward_has_23_hours_of_polls() -> None:
    start, end = service_hours(Mode.RAIL, date(2027, 3, 14))

    assert len(scheduled_polls(start, end, timedelta(seconds=30))) == 23 * 120


def test_scheduled_polls_start_on_the_first_poll_time_at_or_after_the_start() -> None:
    start = datetime(2026, 12, 12, 9, 0, 10, tzinfo=UTC)
    end = datetime(2026, 12, 12, 9, 2, tzinfo=UTC)

    assert scheduled_polls(start, end, timedelta(seconds=30)) == [
        datetime(2026, 12, 12, 9, 0, 30, tzinfo=UTC),
        datetime(2026, 12, 12, 9, 1, tzinfo=UTC),
        datetime(2026, 12, 12, 9, 1, 30, tzinfo=UTC),
    ]


def test_a_bus_date_with_every_poll_answered_is_fully_covered(store: LocalStore) -> None:
    rows = [
        *every_poll(Feed.BUS_VEHICLES, BUS_START, timedelta(seconds=30), FULL_DAY_30_S),
        *every_poll(Feed.GTFSRT_VEHICLE_POSITIONS, BUS_START, timedelta(seconds=60), FULL_DAY_60_S),
    ]
    write_logs(store, rows, [DAY, DAY + timedelta(days=1)])

    coverage = bus_coverage(store)

    assert coverage[Feed.BUS_VEHICLES] == FeedCoverage(Feed.BUS_VEHICLES, 2880, 2880)
    assert coverage[Feed.GTFSRT_VEHICLE_POSITIONS].percent == 100


def test_a_scheduled_poll_with_no_rows_counts_as_failed(store: LocalStore) -> None:
    rows = every_poll(Feed.BUS_VEHICLES, BUS_START, timedelta(seconds=30), FULL_DAY_30_S - 1)
    write_logs(store, rows, [DAY, DAY + timedelta(days=1)])

    assert bus_coverage(store)[Feed.BUS_VEHICLES].successful_polls == FULL_DAY_30_S - 1


def test_a_feed_with_no_rows_at_all_has_no_coverage(store: LocalStore) -> None:
    rows = every_poll(Feed.BUS_VEHICLES, BUS_START, timedelta(seconds=30), 10)
    write_logs(store, rows, [DAY, DAY + timedelta(days=1)])

    gtfsrt = bus_coverage(store)[Feed.GTFSRT_VEHICLE_POSITIONS]

    assert (gtfsrt.scheduled_polls, gtfsrt.successful_polls, gtfsrt.percent) == (1440, 0, 0.0)


def test_a_call_answered_on_its_retry_counts(store: LocalStore) -> None:
    rows = [
        Row(Feed.BUS_VEHICLES, BUS_START, status="timeout", vehicles=None),
        Row(Feed.BUS_VEHICLES, BUS_START, attempt=2),
    ]
    write_logs(store, rows, [DAY, DAY + timedelta(days=1)])

    assert bus_coverage(store)[Feed.BUS_VEHICLES].successful_polls == 1


def test_a_poll_with_one_call_failed_on_both_attempts_fails(store: LocalStore) -> None:
    rows = [
        Row(Feed.BUS_VEHICLES, BUS_START, call_index=0),
        Row(Feed.BUS_VEHICLES, BUS_START, call_index=1, status="timeout", vehicles=None),
        Row(Feed.BUS_VEHICLES, BUS_START, call_index=1, attempt=2, status="http_error"),
    ]
    write_logs(store, rows, [DAY, DAY + timedelta(days=1)])

    assert bus_coverage(store)[Feed.BUS_VEHICLES].successful_polls == 0


def test_a_poll_answered_ok_with_no_vehicles_fails(store: LocalStore) -> None:
    rows = [
        Row(Feed.BUS_VEHICLES, BUS_START, call_index=0, vehicles=0),
        Row(Feed.BUS_VEHICLES, BUS_START, call_index=1, vehicles=0),
    ]
    write_logs(store, rows, [DAY, DAY + timedelta(days=1)])

    assert bus_coverage(store)[Feed.BUS_VEHICLES].successful_polls == 0


def test_polls_outside_the_service_hours_are_not_counted(store: LocalStore) -> None:
    rows = [
        Row(Feed.BUS_VEHICLES, BUS_START - timedelta(seconds=30)),
        Row(Feed.BUS_VEHICLES, BUS_START + timedelta(days=1)),
    ]
    write_logs(store, rows, [DAY, DAY + timedelta(days=1)])

    assert bus_coverage(store)[Feed.BUS_VEHICLES].successful_polls == 0


def test_a_bus_date_counts_polls_after_midnight_from_the_next_log(store: LocalStore) -> None:
    after_midnight = datetime(2026, 12, 13, 7, 0, tzinfo=UTC)
    write_logs(store, [Row(Feed.BUS_VEHICLES, after_midnight)], [DAY, DAY + timedelta(days=1)])

    assert bus_coverage(store)[Feed.BUS_VEHICLES].successful_polls == 1


def test_a_rail_date_reads_only_its_own_log(store: LocalStore) -> None:
    write_logs(store, [Row(Feed.TRAIN_POSITIONS, RAIL_START)], [DAY])

    coverage = CoverageReader(store).coverage(Mode.RAIL, DAY)

    assert [feed.feed for feed in coverage] == [Feed.TRAIN_POSITIONS, Feed.GTFSRT_VEHICLE_POSITIONS]
    assert coverage[0].successful_polls == 1


def test_a_missing_log_raises_rather_than_counting_its_polls_as_failed(store: LocalStore) -> None:
    write_logs(store, [], [DAY])

    with pytest.raises(ObjectNotFoundError):
        CoverageReader(store).coverage(Mode.BUS, DAY)
