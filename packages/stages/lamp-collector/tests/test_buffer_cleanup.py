from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from lamp_collector.buffer_cleanup import BufferCleaner, CleanupReport
from lamp_collector.upload_log import UploadLog, upload_entry
from lamp_storage import LocalStore

RAW_KEY = "raw/bus_vehicles/2026-11-27/20261127T150000Z-00-1.json.gz"
RAW_TIME = datetime(2026, 11, 27, 15, 0, tzinfo=UTC)
JOURNAL_KEY = "coverage/journal/2026-11-27/20261127T15Z.jsonl"
ROUTES_KEY = "raw/bus_routes/2026-11-27/20261127T150000Z-00-1.json.gz"
PATTERNS_KEY = "raw/bus_patterns/2026-11-27/20261127T150000Z-00-1.json.gz"
WEEK_LATER = RAW_TIME + timedelta(days=7)
JUST_OVER_A_WEEK = WEEK_LATER + timedelta(seconds=1)


@pytest.fixture
def buffer(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path)


def uploaded(buffer: LocalStore, key: str, data: bytes = b"body\n") -> None:
    """Buffer a file and log it as uploaded, as an upload pass would."""
    buffer.put(key, data)
    UploadLog(buffer).record(upload_entry(key, data))


def cleaner(buffer: LocalStore, *, delete: bool = True) -> BufferCleaner:
    return BufferCleaner(buffer, UploadLog(buffer), delete=delete)


def test_an_uploaded_copy_over_7_days_old_is_deleted(buffer: LocalStore) -> None:
    uploaded(buffer, RAW_KEY)

    report = cleaner(buffer).run(JUST_OVER_A_WEEK)

    assert report == CleanupReport(deleted=1)
    assert not buffer.exists(RAW_KEY)


def test_a_copy_exactly_7_days_old_is_kept(buffer: LocalStore) -> None:
    uploaded(buffer, RAW_KEY)

    report = cleaner(buffer).run(WEEK_LATER)

    assert report == CleanupReport()
    assert buffer.exists(RAW_KEY)


def test_a_copy_not_logged_as_uploaded_is_kept(buffer: LocalStore) -> None:
    buffer.put(RAW_KEY, b"body\n")

    report = cleaner(buffer).run(JUST_OVER_A_WEEK)

    assert report == CleanupReport()
    assert buffer.exists(RAW_KEY)


def test_a_copy_that_no_longer_matches_its_upload_is_kept_and_reported(
    buffer: LocalStore, caplog: pytest.LogCaptureFixture
) -> None:
    uploaded(buffer, RAW_KEY)
    buffer.put(RAW_KEY, b"changed\n")

    report = cleaner(buffer).run(JUST_OVER_A_WEEK)

    assert report == CleanupReport(problems=1)
    assert not report.ok
    assert buffer.get(RAW_KEY) == b"changed\n"
    assert f"{RAW_KEY} no longer matches its logged upload" in caplog.text


@pytest.mark.parametrize("key", [ROUTES_KEY, PATTERNS_KEY])
def test_bus_route_lists_and_patterns_are_never_deleted(buffer: LocalStore, key: str) -> None:
    uploaded(buffer, key)

    report = cleaner(buffer).run(JUST_OVER_A_WEEK + timedelta(days=365))

    assert report == CleanupReport()
    assert buffer.exists(key)


def test_a_journal_file_is_aged_from_the_start_of_its_hour(buffer: LocalStore) -> None:
    uploaded(buffer, JOURNAL_KEY)

    assert cleaner(buffer).run(WEEK_LATER) == CleanupReport()
    assert cleaner(buffer).run(JUST_OVER_A_WEEK) == CleanupReport(deleted=1)
    assert not buffer.exists(JOURNAL_KEY)


def test_a_logged_file_with_an_unexpected_name_is_kept_and_reported(
    buffer: LocalStore, caplog: pytest.LogCaptureFixture
) -> None:
    key = "raw/bus_vehicles/2026-11-27/latest.json.gz"
    uploaded(buffer, key)

    report = cleaner(buffer).run(JUST_OVER_A_WEEK)

    assert report == CleanupReport(problems=1)
    assert buffer.exists(key)
    assert "is not named for a UTC poll time" in caplog.text


def test_a_log_file_stays_while_any_of_its_files_is_buffered(buffer: LocalStore) -> None:
    uploaded(buffer, RAW_KEY)
    uploaded(buffer, ROUTES_KEY)

    cleaner(buffer).run(JUST_OVER_A_WEEK)

    assert list(buffer.list_keys("uploads/")) == ["uploads/2026-11-27.jsonl"]


def test_with_deletion_off_the_copies_that_qualify_are_counted_and_kept(
    buffer: LocalStore, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    uploaded(buffer, RAW_KEY)
    uploaded(buffer, JOURNAL_KEY)

    report = cleaner(buffer, delete=False).run(JUST_OVER_A_WEEK)

    assert report == CleanupReport(deleted=2)
    assert buffer.exists(RAW_KEY)
    assert buffer.exists(JOURNAL_KEY)
    assert "would delete 1 buffered copy in raw/bus_vehicles/2026-11-27/" in caplog.text
    assert "would delete 1 buffered copy in coverage/journal/2026-11-27/" in caplog.text


def test_each_folder_gets_one_summary_line(
    buffer: LocalStore, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    uploaded(buffer, RAW_KEY)
    uploaded(buffer, RAW_KEY.replace("-00-1", "-01-1"))

    cleaner(buffer).run(JUST_OVER_A_WEEK)

    assert caplog.text.count("deleted 2 buffered copies in raw/bus_vehicles/2026-11-27/") == 1


def test_the_upload_log_forgets_deleted_copies_and_keeps_the_rest(buffer: LocalStore) -> None:
    uploaded(buffer, RAW_KEY)
    uploaded(buffer, ROUTES_KEY)
    young_key = "raw/bus_vehicles/2026-11-27/20261127T160000Z-00-1.json.gz"
    uploaded(buffer, young_key)

    cleaner(buffer).run(RAW_TIME + timedelta(days=7, minutes=30))

    assert set(UploadLog(buffer).entries()) == {ROUTES_KEY, young_key}


def test_with_deletion_off_the_upload_log_is_left_alone(buffer: LocalStore) -> None:
    uploaded(buffer, RAW_KEY)
    UploadLog(buffer).record(upload_entry(JOURNAL_KEY, b"gone\n"))

    cleaner(buffer, delete=False).run(JUST_OVER_A_WEEK)

    assert set(UploadLog(buffer).entries()) == {RAW_KEY, JOURNAL_KEY}
