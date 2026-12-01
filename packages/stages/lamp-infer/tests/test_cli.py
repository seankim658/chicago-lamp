from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import boto3
import pytest
from lamp_infer import cli
from lamp_infer.cli import EXIT_BAD_INPUT, EXIT_FAILED, main
from lamp_infer.day import DayInference
from moto import mock_aws

BUCKET = "chicago-lamp-private"
STORAGE_KEY = "infer-secret-access-key-0123456789"
# 9 pm on 28 November in Chicago.
NOW = datetime(2026, 11, 29, 3, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def storage_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings for a moto bucket, run from a folder with no .env, so no test reaches a real one."""
    monkeypatch.chdir(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setenv("LAMP_PRIVATE_BUCKET", BUCKET)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", STORAGE_KEY)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("LAMP_INFER_WORK_DIR", str(work))
    monkeypatch.delenv("LAMP_S3_ENDPOINT_URL", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    monkeypatch.setattr(cli, "utc_now", lambda: NOW)


@pytest.fixture
def bucket() -> Iterator[None]:
    with mock_aws():
        boto3.client("s3").create_bucket(Bucket=BUCKET)
        yield


@pytest.fixture
def chosen(monkeypatch: pytest.MonkeyPatch) -> list[date]:
    """The service dates the run infers, in order, without reading any input."""
    days: list[date] = []

    def infer(_self: object, day: date) -> bool:
        days.append(day)
        return day != date(2026, 11, 25)

    monkeypatch.setattr(DayInference, "infer", infer)
    return days


@pytest.mark.usefixtures("bucket")
def test_run_without_dates_infers_the_recent_ready_dates(chosen: list[date]) -> None:
    assert main(["run"]) == EXIT_FAILED

    assert chosen == [date(2026, 11, 24), date(2026, 11, 25), date(2026, 11, 26)]


@pytest.mark.usefixtures("bucket")
def test_run_with_dates_infers_each_once_in_order(chosen: list[date]) -> None:
    arguments = ["run", "--date", "2026-11-26", "--date", "2026-11-20", "--date", "2026-11-26"]

    assert main(arguments) == 0

    assert chosen == [date(2026, 11, 20), date(2026, 11, 26)]


@pytest.mark.usefixtures("bucket")
def test_a_date_whose_next_date_has_not_ended_is_refused_before_any_work(
    chosen: list[date], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", "--date", "2026-11-26", "--date", "2026-11-27"]) == EXIT_BAD_INPUT

    assert chosen == []
    assert "service date 2026-11-27 needs collection date 2026-11-28" in capsys.readouterr().err


@pytest.mark.usefixtures("bucket")
def test_a_failing_date_logs_why_and_exits_1(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--date", "2026-11-26"]) == EXIT_FAILED

    err = capsys.readouterr().err
    assert "compacted/bus_vehicles/2026-11-26.parquet is not in storage" in err
    assert STORAGE_KEY not in err


def test_settings_that_are_not_valid_exit_2_without_showing_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LAMP_INFER_WORK_DIR", str(tmp_path / "missing"))

    assert main(["run", "--date", "2026-11-26"]) == EXIT_BAD_INPUT

    err = capsys.readouterr().err
    assert "lamp-infer: the settings are not valid" in err
    assert "lamp_infer_work_dir" in err
    assert STORAGE_KEY not in err
