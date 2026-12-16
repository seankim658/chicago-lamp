from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from lamp_collector.feeds import bus_vehicles
from lamp_collector.fetch import FetchResult
from lamp_collector.journal import CallRecord, JournalWriter
from lamp_collector.journal_attempts import InvalidJournalRowError, recent_attempts
from lamp_collector.responses import Reading
from lamp_schemas import CallId, Status, journal_key
from lamp_storage import LocalStore

NOW = datetime(2026, 11, 27, 6, 3, 15, tzinfo=UTC)
BUS = bus_vehicles(["22"])


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path)


def record(store: LocalStore, poll: datetime, status: Status = Status.OK) -> None:
    result = FetchResult(BUS, poll, poll, http_status=200, body=b"{}")
    call = CallId(poll, call_index=0, attempt=1)
    JournalWriter(store).record(CallRecord(call, result, Reading(status), raw_path=None))


def test_a_lookback_over_two_hours_reads_every_hours_file(store: LocalStore) -> None:
    polls = [NOW - timedelta(minutes=minutes) for minutes in (5, 65, 125)]
    for poll in polls:
        record(store, poll)

    attempts = list(recent_attempts(store, NOW, timedelta(minutes=130)))

    assert sorted(attempt.poll_time_utc for attempt in attempts) == sorted(polls)


def test_an_hour_before_the_lookback_is_not_read(store: LocalStore) -> None:
    record(store, NOW - timedelta(minutes=65))

    assert list(recent_attempts(store, NOW, timedelta(minutes=16))) == []


def test_an_attempt_that_is_not_ok_is_read_as_not_ok(store: LocalStore) -> None:
    record(store, NOW - timedelta(minutes=1), Status.TIMEOUT)

    [attempt] = recent_attempts(store, NOW, timedelta(minutes=16))

    assert attempt.feed == "bus_vehicles"
    assert attempt.call_index == 0
    assert not attempt.ok


def test_an_attempt_keeps_how_many_vehicles_it_listed(store: LocalStore) -> None:
    poll = NOW - timedelta(minutes=1)
    result = FetchResult(BUS, poll, poll, http_status=200, body=b"{}")
    reading = Reading(Status.OK, vehicle_count=12)
    JournalWriter(store).record(CallRecord(CallId(poll, 0, 1), result, reading, raw_path=None))

    [attempt] = recent_attempts(store, NOW, timedelta(minutes=16))

    assert attempt.vehicles == 12


def test_a_row_whose_vehicle_count_is_not_a_number_is_rejected(
    store: LocalStore, tmp_path: Path
) -> None:
    path = tmp_path / journal_key(NOW)
    path.parent.mkdir(parents=True)
    path.write_bytes(
        b'{"feed":"bus_vehicles","poll_time_utc":"2026-11-27T06:00:00+00:00","call_index":0,'
        b'"status":"ok","vehicle_count":"12"}\n'
    )

    with pytest.raises(InvalidJournalRowError, match="vehicle_count"):
        list(recent_attempts(store, NOW, timedelta(minutes=16)))


def test_a_row_missing_its_status_is_rejected(store: LocalStore, tmp_path: Path) -> None:
    path = tmp_path / journal_key(NOW)
    path.parent.mkdir(parents=True)
    path.write_bytes(
        b'{"feed":"bus_vehicles","poll_time_utc":"2026-11-27T06:00:00+00:00","call_index":0}\n'
    )

    with pytest.raises(InvalidJournalRowError, match="call index and status"):
        list(recent_attempts(store, NOW, timedelta(minutes=16)))
