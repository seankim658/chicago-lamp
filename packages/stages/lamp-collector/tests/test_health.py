from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from lamp_collector.feeds import FeedRequest, bus_vehicles, gtfs_realtime, train_positions
from lamp_collector.fetch import FetchResult
from lamp_collector.health import HealthCheck
from lamp_collector.journal import CallRecord, JournalWriter
from lamp_collector.responses import Reading
from lamp_schemas import CallId, Feed, Status, journal_key
from lamp_storage import LocalStore

NOW = datetime(2026, 11, 27, 6, 3, 15, tzinfo=UTC)
FEEDS = frozenset({Feed.BUS_VEHICLES, Feed.TRAIN_POSITIONS})
BUS = bus_vehicles(["22"])
TRAIN = train_positions()


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path)


def check(store: LocalStore, tmp_path: Path, min_free_bytes: int = 0) -> list[str]:
    return HealthCheck(store, tmp_path, FEEDS, min_free_bytes=min_free_bytes).problems(NOW)


def record(
    store: LocalStore,
    request: FeedRequest,
    ago: timedelta,
    status: Status = Status.OK,
    call_index: int = 0,
    attempt: int = 1,
    vehicles: int = 1,
) -> None:
    """Journal one attempt. An answer that ended ok lists the vehicles given."""
    poll = NOW - ago
    poll = poll.replace(microsecond=0)
    result = FetchResult(request, poll, poll, http_status=200, body=b"{}")
    call = CallId(poll, call_index=call_index, attempt=attempt)
    reading = Reading(status, vehicle_count=vehicles if status is Status.OK else None)
    JournalWriter(store).record(CallRecord(call, result, reading, raw_path=None))


def both_feeds_ok(store: LocalStore, ago: timedelta) -> None:
    record(store, BUS, ago)
    record(store, TRAIN, ago)


def test_feeds_with_a_recent_successful_poll_are_healthy(store: LocalStore, tmp_path: Path) -> None:
    both_feeds_ok(store, timedelta(seconds=45))

    assert check(store, tmp_path) == []


def test_a_feed_with_no_rows_is_reported(store: LocalStore, tmp_path: Path) -> None:
    record(store, BUS, timedelta(seconds=45))

    assert check(store, tmp_path) == ["train_positions: no successful poll in the last 10 minutes"]


def test_failed_polls_after_an_old_success_are_reported_with_its_time(
    store: LocalStore, tmp_path: Path
) -> None:
    record(store, BUS, timedelta(seconds=45))
    record(store, TRAIN, timedelta(minutes=10, seconds=15))
    record(store, TRAIN, timedelta(minutes=5), Status.TIMEOUT)

    assert check(store, tmp_path) == ["train_positions: no successful poll since 05:53:00 UTC"]


def test_a_poll_with_one_failed_call_is_not_a_success(store: LocalStore, tmp_path: Path) -> None:
    record(store, TRAIN, timedelta(seconds=45))
    record(store, BUS, timedelta(seconds=45), call_index=0)
    record(store, BUS, timedelta(seconds=45), Status.HTTP_ERROR, call_index=1)
    record(store, BUS, timedelta(seconds=45), Status.HTTP_ERROR, call_index=1, attempt=2)

    assert check(store, tmp_path) == ["bus_vehicles: no successful poll in the last 10 minutes"]


def test_polls_that_answer_ok_with_no_vehicles_are_reported(
    store: LocalStore, tmp_path: Path
) -> None:
    record(store, BUS, timedelta(seconds=45))
    for minutes in range(1, 11):
        record(store, TRAIN, timedelta(minutes=minutes), vehicles=0)

    assert check(store, tmp_path) == [
        "train_positions: no poll listed any vehicles in the last 10 minutes, "
        "though some answered ok"
    ]


def test_empty_answers_after_an_old_success_are_reported_with_its_time(
    store: LocalStore, tmp_path: Path
) -> None:
    record(store, BUS, timedelta(seconds=45))
    record(store, TRAIN, timedelta(minutes=10, seconds=15))
    record(store, TRAIN, timedelta(minutes=5), vehicles=0)

    assert check(store, tmp_path) == [
        "train_positions: no poll listed any vehicles since 05:53:00 UTC, "
        "though later ones answered ok"
    ]


def test_one_empty_answer_among_polls_with_vehicles_is_healthy(
    store: LocalStore, tmp_path: Path
) -> None:
    both_feeds_ok(store, timedelta(minutes=2))
    record(store, BUS, timedelta(seconds=45))
    record(store, TRAIN, timedelta(seconds=45), vehicles=0)

    assert check(store, tmp_path) == []


def test_a_bus_call_with_no_vehicles_counts_when_the_poll_lists_some(
    store: LocalStore, tmp_path: Path
) -> None:
    # A call whose routes are all out of service overnight lists none.
    record(store, TRAIN, timedelta(seconds=45))
    record(store, BUS, timedelta(seconds=45), call_index=0, vehicles=0)
    record(store, BUS, timedelta(seconds=45), call_index=1, vehicles=3)

    assert check(store, tmp_path) == []


def test_a_feed_that_lists_no_vehicles_succeeds_without_them(
    store: LocalStore, tmp_path: Path
) -> None:
    both_feeds_ok(store, timedelta(seconds=45))
    trip_updates = gtfs_realtime(Feed.GTFSRT_TRIP_UPDATES)
    poll = (NOW - timedelta(seconds=45)).replace(microsecond=0)
    result = FetchResult(trip_updates, poll, poll, http_status=200, body=b"")
    call = CallId(poll, call_index=0, attempt=1)
    JournalWriter(store).record(CallRecord(call, result, Reading(Status.OK), raw_path=None))
    feeds = {*FEEDS, Feed.GTFSRT_TRIP_UPDATES}

    assert HealthCheck(store, tmp_path, feeds, min_free_bytes=0).problems(NOW) == []


def test_a_call_that_succeeds_on_its_retry_counts(store: LocalStore, tmp_path: Path) -> None:
    record(store, TRAIN, timedelta(seconds=45))
    record(store, BUS, timedelta(seconds=45), Status.CONNECTION_ERROR)
    record(store, BUS, timedelta(seconds=45), attempt=2)

    assert check(store, tmp_path) == []


def test_a_success_in_the_previous_hours_file_counts(store: LocalStore, tmp_path: Path) -> None:
    both_feeds_ok(store, timedelta(minutes=6))

    assert journal_key(NOW - timedelta(minutes=6)) != journal_key(NOW)
    assert check(store, tmp_path) == []


def test_a_row_still_being_written_is_ignored(store: LocalStore, tmp_path: Path) -> None:
    both_feeds_ok(store, timedelta(seconds=45))
    path = tmp_path / journal_key(NOW)
    with path.open("ab") as file:
        file.write(b'{"feed":"train_po')

    assert check(store, tmp_path) == []


def train_polls_losing(store: LocalStore, lost: range) -> None:
    """Record the 30 train polls before the newest minute, newest first, those in `lost` failing."""
    for number in range(30):
        ago = timedelta(seconds=75 + 30 * number)
        if number in lost:
            record(store, TRAIN, ago, Status.HTTP_ERROR)
            record(store, TRAIN, ago, Status.HTTP_ERROR, attempt=2)
        else:
            record(store, TRAIN, ago)


def test_a_feed_losing_over_10_percent_of_its_calls_is_reported(
    store: LocalStore, tmp_path: Path
) -> None:
    record(store, BUS, timedelta(seconds=45))
    train_polls_losing(store, lost=range(4))

    assert check(store, tmp_path) == [
        "train_positions: 4 of 30 calls (13.3%) failed on every attempt "
        "in the 15 minutes to 06:02:15 UTC"
    ]


def test_lost_calls_in_the_previous_hours_file_count(store: LocalStore, tmp_path: Path) -> None:
    record(store, BUS, timedelta(seconds=45))
    train_polls_losing(store, lost=range(26, 30))

    assert journal_key(NOW - timedelta(seconds=75 + 30 * 26)) != journal_key(NOW)
    assert check(store, tmp_path)[0].startswith("train_positions: 4 of 30 calls")


def test_a_feed_with_no_successful_poll_is_not_also_reported_for_lost_calls(
    store: LocalStore, tmp_path: Path
) -> None:
    record(store, BUS, timedelta(seconds=45))
    train_polls_losing(store, lost=range(30))

    assert check(store, tmp_path) == ["train_positions: no successful poll in the last 10 minutes"]


def test_feeds_outside_the_expected_set_are_not_checked(store: LocalStore, tmp_path: Path) -> None:
    both_feeds_ok(store, timedelta(seconds=45))

    problems = HealthCheck(store, tmp_path, {Feed.BUS_VEHICLES}, min_free_bytes=0).problems(NOW)

    assert problems == []


def test_a_file_waiting_over_2_hours_for_upload_is_reported(
    store: LocalStore, tmp_path: Path
) -> None:
    both_feeds_ok(store, timedelta(seconds=45))
    old_raw = "raw/bus_vehicles/2026-11-26/20261127T030000Z-00-1.json.gz"
    store.put(old_raw, b"raw body")

    problems = check(store, tmp_path)

    assert len(problems) == 1
    assert problems[0].startswith("upload: 1 file has waited over 2 hours")


def test_low_free_disk_space_is_reported(store: LocalStore, tmp_path: Path) -> None:
    both_feeds_ok(store, timedelta(seconds=45))

    problems = check(store, tmp_path, min_free_bytes=10**18)

    assert len(problems) == 1
    assert problems[0].startswith("disk: ")
    assert " GB free under " in problems[0]


def test_a_missing_buffer_folder_is_reported(tmp_path: Path) -> None:
    missing = tmp_path / "buffer"

    problems = HealthCheck(LocalStore(missing), missing, FEEDS, min_free_bytes=0).problems(NOW)

    assert problems == [f"buffer: {missing} does not exist"]
