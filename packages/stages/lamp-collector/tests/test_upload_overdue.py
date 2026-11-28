from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from lamp_collector.upload_log import UploadLog, upload_entry
from lamp_collector.upload_overdue import upload_problems
from lamp_storage import LocalStore

RAW_KEY = "raw/bus_vehicles/2026-11-27/20261127T150000Z-00-1.json.gz"
LATER_RAW_KEY = "raw/train_positions/2026-11-27/20261127T151500Z-00-1.json.gz"
JOURNAL_KEY = "coverage/journal/2026-11-27/20261127T15Z.jsonl"
RAW_DUE = datetime(2026, 11, 27, 15, 0, tzinfo=UTC)
# The journal file above is due at 16:05 UTC.
JOURNAL_DUE = datetime(2026, 11, 27, 16, 5, tzinfo=UTC)
TWO_HOURS = timedelta(hours=2)
SECOND = timedelta(seconds=1)


@pytest.fixture
def buffer(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path)


def log_upload(buffer: LocalStore, key: str) -> None:
    UploadLog(buffer).record(upload_entry(key, buffer.get(key)))


def test_a_logged_file_is_never_overdue(buffer: LocalStore) -> None:
    buffer.put(RAW_KEY, b"raw body")
    log_upload(buffer, RAW_KEY)

    assert upload_problems(buffer, RAW_DUE + timedelta(days=30)) == []


def test_a_raw_file_is_overdue_once_2_hours_pass_after_its_poll_time(
    buffer: LocalStore,
) -> None:
    buffer.put(RAW_KEY, b"raw body")

    assert upload_problems(buffer, RAW_DUE + TWO_HOURS) == []
    assert upload_problems(buffer, RAW_DUE + TWO_HOURS + SECOND) == [
        f"upload: 1 file has waited over 2 hours, the oldest {RAW_KEY}, "
        "due since 2026-11-27 15:00 UTC"
    ]


def test_a_journal_file_gets_2_hours_from_when_it_is_due(buffer: LocalStore) -> None:
    buffer.put(JOURNAL_KEY, b'{"feed":"bus_vehicles"}\n')

    assert upload_problems(buffer, JOURNAL_DUE + TWO_HOURS) == []
    assert len(upload_problems(buffer, JOURNAL_DUE + TWO_HOURS + SECOND)) == 1


def test_a_journal_file_ending_in_half_a_row_still_counts(buffer: LocalStore) -> None:
    buffer.put(JOURNAL_KEY, b'{"feed":"bus_vehicles"}\n{"feed":')

    assert len(upload_problems(buffer, JOURNAL_DUE + TWO_HOURS + SECOND)) == 1


def test_overdue_files_are_counted_in_one_problem_naming_the_oldest(
    buffer: LocalStore,
) -> None:
    buffer.put(LATER_RAW_KEY, b"later body")
    buffer.put(RAW_KEY, b"raw body")
    buffer.put(JOURNAL_KEY, b'{"feed":"bus_vehicles"}\n')

    assert upload_problems(buffer, JOURNAL_DUE + TWO_HOURS + SECOND) == [
        f"upload: 3 files have waited over 2 hours, the oldest {RAW_KEY}, "
        "due since 2026-11-27 15:00 UTC"
    ]


def test_with_no_upload_log_every_overdue_file_counts(buffer: LocalStore) -> None:
    buffer.put(RAW_KEY, b"raw body")
    buffer.put(LATER_RAW_KEY, b"later body")

    problems = upload_problems(buffer, RAW_DUE + timedelta(days=1))

    assert problems[0].startswith("upload: 2 files have waited over 2 hours")


def test_files_outside_the_uploaded_folders_are_not_checked(buffer: LocalStore) -> None:
    buffer.put("notes/readme.txt", b"not collected data")

    assert upload_problems(buffer, RAW_DUE + timedelta(days=1)) == []


def test_a_file_not_named_for_a_time_is_reported(buffer: LocalStore) -> None:
    buffer.put("coverage/journal/2026-11-27/latest.jsonl", b"{}\n")

    assert upload_problems(buffer, RAW_DUE) == [
        "upload: file 'coverage/journal/2026-11-27/latest.jsonl' is not named for a UTC hour"
    ]


def test_an_unreadable_upload_log_is_reported(buffer: LocalStore) -> None:
    buffer.put(RAW_KEY, b"raw body")
    buffer.put("uploads/2026-11-27.jsonl", b"not json\n")

    problems = upload_problems(buffer, RAW_DUE)

    assert problems == ["upload: cannot read a line of uploads/2026-11-27.jsonl: b'not json'"]
