from datetime import UTC, datetime, timedelta

import pytest
from lamp_collector.upload_rules import UnexpectedFileNameError, due_time, is_due, name_time

RAW_KEY = "raw/bus_vehicles/2026-11-27/20261127T150000Z-00-1.json.gz"
JOURNAL_KEY = "coverage/journal/2026-11-27/20261127T15Z.jsonl"
# The journal file above may be uploaded from 16:05 UTC.
JOURNAL_DUE = datetime(2026, 11, 27, 16, 5, tzinfo=UTC)


def test_a_raw_file_is_due_whatever_the_time() -> None:
    assert is_due(RAW_KEY, datetime(2000, 1, 1, tzinfo=UTC))


def test_a_journal_file_is_due_5_minutes_after_its_hour_ends() -> None:
    assert not is_due(JOURNAL_KEY, JOURNAL_DUE - timedelta(microseconds=1))
    assert is_due(JOURNAL_KEY, JOURNAL_DUE)


def test_a_journal_file_not_named_for_an_hour_raises() -> None:
    with pytest.raises(UnexpectedFileNameError, match=r"latest\.jsonl"):
        is_due("coverage/journal/2026-11-27/latest.jsonl", JOURNAL_DUE)


def test_a_raw_file_is_due_from_its_poll_time() -> None:
    assert due_time(RAW_KEY) == datetime(2026, 11, 27, 15, 0, tzinfo=UTC)


def test_a_journal_file_is_due_5_minutes_after_its_hour() -> None:
    assert due_time(JOURNAL_KEY) == JOURNAL_DUE


def test_a_journal_file_is_named_for_the_start_of_its_hour() -> None:
    assert name_time(JOURNAL_KEY) == datetime(2026, 11, 27, 15, tzinfo=UTC)


def test_a_raw_file_is_named_for_its_poll_time() -> None:
    assert name_time(RAW_KEY) == datetime(2026, 11, 27, 15, 0, tzinfo=UTC)


def test_a_raw_file_not_named_for_a_poll_time_raises() -> None:
    with pytest.raises(UnexpectedFileNameError, match="a UTC poll time"):
        due_time("raw/bus_vehicles/2026-11-27/latest.json.gz")
