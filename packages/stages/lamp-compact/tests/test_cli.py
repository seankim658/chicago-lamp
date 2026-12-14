import fcntl
import gzip
import json
import re
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import boto3
import pytest
from lamp_compact import cli
from lamp_compact.cli import EXIT_BAD_INPUT, EXIT_FAILED, main
from lamp_compact.day import DayCompactor
from moto import mock_aws

Row = dict[str, object]

BUCKET = "chicago-lamp-private"
STORAGE_KEY = "compact-secret-access-key-0123456789"
STATE_FILE = "state/compact-state.json"
# 9 pm on 28 November in Chicago.
NOW = datetime(2026, 11, 29, 3, 0, tzinfo=UTC)


@pytest.fixture
def bucket(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A moto bucket and the settings for it, run from a folder with no .env."""
    monkeypatch.chdir(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setenv("LAMP_PRIVATE_BUCKET", BUCKET)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", STORAGE_KEY)
    monkeypatch.setenv("LAMP_COMPACT_WORK_DIR", str(work))
    (tmp_path / "state").mkdir()
    monkeypatch.setenv("LAMP_COMPACT_STATE_FILE", str(tmp_path / STATE_FILE))
    monkeypatch.delenv("LAMP_S3_ENDPOINT_URL", raising=False)
    monkeypatch.setattr(cli, "utc_now", lambda: NOW)
    with mock_aws():
        boto3.client("s3").create_bucket(Bucket=BUCKET)
        yield


def put(key: str, data: bytes) -> None:
    boto3.client("s3").put_object(Bucket=BUCKET, Key=key, Body=data)


def bucket_keys() -> list[str]:
    listing = boto3.client("s3").list_objects_v2(Bucket=BUCKET)
    return sorted(item["Key"] for item in listing.get("Contents", []))


def journal(day: str, rows: bytes) -> None:
    put(f"coverage/journal/{day}/{day.replace('-', '')}T12Z.jsonl", rows)


@pytest.mark.usefixtures("bucket")
def test_run_with_a_date_writes_its_coverage_file(
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    journal("2026-11-27", make_journal(make_row(raw_path=None)))

    assert main(["run", "--date", "2026-11-27"]) == 0

    assert "coverage/2026-11-27.parquet" in bucket_keys()
    assert (
        "compacted 2026-11-27: 1 rows into coverage/2026-11-27.parquet" in capsys.readouterr().err
    )


@pytest.mark.usefixtures("bucket")
def test_a_run_logs_the_most_memory_it_held(
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    journal("2026-11-27", make_journal(make_row(raw_path=None)))

    assert main(["run", "--date", "2026-11-27"]) == 0

    peak = re.search(r"held at most (\d+) MB of memory", capsys.readouterr().err)
    assert peak is not None
    assert int(peak.group(1)) > 0


@pytest.mark.usefixtures("bucket")
def test_a_failed_run_still_logs_the_most_memory_it_held(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["run", "--date", "2026-11-27"]) == EXIT_FAILED

    assert "held at most" in capsys.readouterr().err


@pytest.mark.usefixtures("bucket")
def test_run_with_no_date_compacts_the_three_most_recent_finished_dates(
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    for day in ("2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28"):
        journal(day, make_journal(make_row(raw_path=None)))

    assert main(["run"]) == 0

    assert [key for key in bucket_keys() if key.startswith("coverage/2")] == [
        "coverage/2026-11-25.parquet",
        "coverage/2026-11-26.parquet",
        "coverage/2026-11-27.parquet",
    ]


@pytest.mark.usefixtures("bucket")
def test_run_writes_every_feed_file_beside_the_coverage_file(
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    raw = "raw/bus_vehicles/2026-11-27/20261128T043000Z-00-1.json.gz"
    vehicle = {"vid": "1001", "tmstmp": "20261127 22:29:55"}
    put(raw, gzip.compress(json.dumps({"bustime-response": {"vehicle": vehicle}}).encode()))
    journal("2026-11-27", make_journal(make_row(raw_path=raw)))

    assert main(["run", "--date", "2026-11-27"]) == 0

    assert [key for key in bucket_keys() if key.endswith(".parquet")] == [
        "compacted/bus_patterns/2026-11-27.parquet",
        "compacted/bus_routes/2026-11-27.parquet",
        "compacted/bus_vehicles/2026-11-27.parquet",
        "compacted/gtfsrt_trip_updates/2026-11-27.parquet",
        "compacted/gtfsrt_vehicle_positions/2026-11-27.parquet",
        "compacted/train_positions/2026-11-27.parquet",
        "coverage/2026-11-27.parquet",
    ]


@pytest.mark.usefixtures("bucket")
def test_a_failed_date_does_not_stop_the_others_and_exits_1(
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    journal("2026-11-27", make_journal(make_row(raw_path=None)))

    assert main(["run", "--date", "2026-11-26", "--date", "2026-11-27"]) == EXIT_FAILED

    assert "coverage/2026-11-27.parquet" in bucket_keys()
    assert "could not compact 2026-11-26" in capsys.readouterr().err


@pytest.mark.usefixtures("bucket")
def test_a_date_that_has_not_ended_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--date", "2026-11-28"]) == EXIT_BAD_INPUT

    assert "2026-11-28 has not ended in Chicago yet" in capsys.readouterr().err
    assert bucket_keys() == []


def test_missing_settings_exit_2_without_showing_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", STORAGE_KEY)
    monkeypatch.delenv("LAMP_PRIVATE_BUCKET", raising=False)
    monkeypatch.setattr(cli, "utc_now", lambda: NOW)

    assert main(["run"]) == EXIT_BAD_INPUT

    error = capsys.readouterr().err
    assert "the settings are not valid" in error
    assert STORAGE_KEY not in error


@pytest.mark.usefixtures("bucket")
def test_a_memory_limit_too_small_to_work_in_exits_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LAMP_COMPACT_MEMORY_LIMIT_MB", "50")

    assert main(["run"]) == EXIT_BAD_INPUT

    error = capsys.readouterr().err
    assert "lamp_compact_memory_limit_mb" in error
    assert bucket_keys() == []


@pytest.mark.usefixtures("bucket")
def test_the_storage_key_never_reaches_the_log(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    journal("2026-11-27", b"%s\n" % STORAGE_KEY.encode())

    assert main(["run", "--date", "2026-11-27"]) == EXIT_FAILED

    assert STORAGE_KEY not in capsys.readouterr().err


@pytest.mark.usefixtures("bucket")
def test_a_nightly_run_that_writes_every_date_records_its_success(
    tmp_path: Path, make_row: Callable[..., Row], make_journal: Callable[..., bytes]
) -> None:
    for day in ("2026-11-25", "2026-11-26", "2026-11-27"):
        journal(day, make_journal(make_row(raw_path=None)))

    assert main(["run"]) == 0

    assert json.loads((tmp_path / STATE_FILE).read_text()) == {
        "dates": ["2026-11-25", "2026-11-26", "2026-11-27"],
        "finished_utc": NOW.isoformat(),
    }


@pytest.mark.usefixtures("bucket")
def test_a_nightly_run_with_a_failed_date_leaves_the_earlier_record(
    tmp_path: Path, make_row: Callable[..., Row], make_journal: Callable[..., bytes]
) -> None:
    (tmp_path / STATE_FILE).write_text("earlier\n")
    for day in ("2026-11-26", "2026-11-27"):
        journal(day, make_journal(make_row(raw_path=None)))

    assert main(["run"]) == EXIT_FAILED

    assert (tmp_path / STATE_FILE).read_text() == "earlier\n"


@pytest.mark.usefixtures("bucket")
def test_a_run_of_chosen_dates_never_records_a_success(
    tmp_path: Path, make_row: Callable[..., Row], make_journal: Callable[..., bytes]
) -> None:
    journal("2026-11-27", make_journal(make_row(raw_path=None)))

    assert main(["run", "--date", "2026-11-27"]) == 0

    assert not (tmp_path / STATE_FILE).exists()


@pytest.mark.usefixtures("bucket")
def test_a_success_that_cannot_be_recorded_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "missing" / "compact-state.json"
    monkeypatch.setenv("LAMP_COMPACT_STATE_FILE", str(missing))
    for day in ("2026-11-25", "2026-11-26", "2026-11-27"):
        journal(day, make_journal(make_row(raw_path=None)))

    assert main(["run"]) == EXIT_FAILED

    assert f"compacted every date, but could not record it in {missing}" in (
        capsys.readouterr().err
    )


def lock_is_held(path: Path) -> bool:
    """Whether the batch lock is held, by trying to take it through a second open file."""
    with path.open("a", encoding="utf-8") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


@pytest.mark.usefixtures("bucket")
def test_a_run_holds_the_batch_lock_while_it_compacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = tmp_path / "batch.lock"
    monkeypatch.setenv("LAMP_BATCH_LOCK_FILE", str(lock))
    held: list[bool] = []

    def compact(_self: object, day: date) -> bool:
        held.append(lock_is_held(lock))
        return True

    monkeypatch.setattr(DayCompactor, "compact", compact)

    assert main(["run", "--date", "2026-11-27"]) == 0

    assert held == [True]
    assert not lock_is_held(lock)


@pytest.mark.usefixtures("bucket")
def test_a_batch_lock_that_cannot_be_opened_exits_2_before_any_work(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    lock = tmp_path / "missing" / "batch.lock"
    monkeypatch.setenv("LAMP_BATCH_LOCK_FILE", str(lock))
    journal("2026-11-27", make_journal(make_row(raw_path=None)))

    assert main(["run", "--date", "2026-11-27"]) == EXIT_BAD_INPUT

    assert "coverage/2026-11-27.parquet" not in bucket_keys()
    assert f"can't open the batch lock {lock}" in capsys.readouterr().err
