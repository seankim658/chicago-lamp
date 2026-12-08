import fcntl
import json
import re
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import boto3
import pytest
from lamp_infer import cli
from lamp_infer.cli import EXIT_BAD_INPUT, EXIT_FAILED, main
from lamp_infer.day import DayInference
from lamp_storage import LocalStore
from moto import mock_aws

BUCKET = "chicago-lamp-private"
STORAGE_KEY = "infer-secret-access-key-0123456789"
STATE_FILE = "state/infer-state.json"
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
    (tmp_path / "state").mkdir()
    monkeypatch.setenv("LAMP_INFER_STATE_FILE", str(tmp_path / STATE_FILE))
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


@pytest.mark.usefixtures("bucket")
def test_a_date_infers_bus_and_rail_each_on_its_own(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--date", "2026-11-26"]) == EXIT_FAILED

    err = capsys.readouterr().err
    assert "could not gather bus inputs for service date 2026-11-26" in err
    assert "could not gather rail inputs for service date 2026-11-26" in err
    assert "compacted/train_positions/2026-11-25.parquet is not in storage" in err


def test_settings_that_are_not_valid_exit_2_without_showing_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LAMP_INFER_WORK_DIR", str(tmp_path / "missing"))

    assert main(["run", "--date", "2026-11-26"]) == EXIT_BAD_INPUT

    err = capsys.readouterr().err
    assert "lamp-infer: the settings are not valid" in err
    assert "lamp_infer_work_dir" in err
    assert STORAGE_KEY not in err


def lock_is_held(path: Path) -> bool:
    """Whether the batch lock is held, by trying to take it through a second open file."""
    with path.open("a", encoding="utf-8") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


@pytest.mark.usefixtures("bucket")
def test_a_run_holds_the_batch_lock_while_it_infers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = tmp_path / "batch.lock"
    monkeypatch.setenv("LAMP_BATCH_LOCK_FILE", str(lock))
    held: list[bool] = []

    def infer(_self: object, day: date) -> bool:
        held.append(lock_is_held(lock))
        return True

    monkeypatch.setattr(DayInference, "infer", infer)

    assert main(["run", "--date", "2026-11-26"]) == 0

    assert held == [True]
    assert not lock_is_held(lock)


@pytest.mark.usefixtures("bucket")
def test_a_batch_lock_that_cannot_be_opened_exits_2_before_any_work(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    chosen: list[date],
    capsys: pytest.CaptureFixture[str],
) -> None:
    lock = tmp_path / "missing" / "batch.lock"
    monkeypatch.setenv("LAMP_BATCH_LOCK_FILE", str(lock))

    assert main(["run", "--date", "2026-11-26"]) == EXIT_BAD_INPUT

    assert chosen == []
    assert f"can't open the batch lock {lock}" in capsys.readouterr().err


@pytest.fixture
def all_succeed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DayInference, "infer", lambda _self, day: True)


@pytest.mark.usefixtures("bucket", "all_succeed")
def test_a_nightly_run_that_infers_every_date_records_its_success(tmp_path: Path) -> None:
    assert main(["run"]) == 0

    assert json.loads((tmp_path / STATE_FILE).read_text()) == {
        "dates": ["2026-11-24", "2026-11-25", "2026-11-26"],
        "finished_utc": NOW.isoformat(),
    }


@pytest.mark.usefixtures("bucket")
def test_a_nightly_run_with_a_failed_date_leaves_the_earlier_record(
    tmp_path: Path, chosen: list[date]
) -> None:
    (tmp_path / STATE_FILE).write_text("earlier\n")

    assert main(["run"]) == EXIT_FAILED

    assert (tmp_path / STATE_FILE).read_text() == "earlier\n"


@pytest.mark.usefixtures("bucket", "all_succeed")
def test_a_run_of_chosen_dates_never_records_a_success(tmp_path: Path) -> None:
    assert main(["run", "--date", "2026-11-26"]) == 0

    assert not (tmp_path / STATE_FILE).exists()


@pytest.mark.usefixtures("bucket", "all_succeed")
def test_a_success_that_cannot_be_recorded_exits_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing" / "infer-state.json"
    monkeypatch.setenv("LAMP_INFER_STATE_FILE", str(missing))

    assert main(["run"]) == EXIT_FAILED

    assert f"inferred every date, but could not record it in {missing}" in (capsys.readouterr().err)


OBSERVATIONS_HEADER = (
    "format_version,observation_id,stop_id,route_id,observed_utc_ms,clock_offset_ms,"
    "clock_checked_utc_ms"
)
# Noon on 7 December in Chicago.
OBSERVED = datetime(2026, 12, 7, 18, 0, 30, tzinfo=UTC)


def write_observations(tmp_path: Path, *rows: str) -> Path:
    path = tmp_path / "observations.csv"
    path.write_text("\n".join([OBSERVATIONS_HEADER, *rows]) + "\n", encoding="utf-8")
    return path


def report_value(report: str, label: str) -> str | None:
    found = re.search(rf"^{re.escape(label)}  +(.+)$", report, re.MULTILINE)
    return None if found is None else found.group(1)


def observation_row(observed: datetime, wait: timedelta = timedelta(minutes=12, seconds=3)) -> str:
    milliseconds = int(observed.timestamp() * 1000)
    checked = int((observed - wait).timestamp() * 1000)
    return f"1,00000000-0000-4000-8000-000000000001,30074,Brn,{milliseconds},-800,{checked}"


@pytest.fixture
def upload(store: LocalStore) -> Callable[[], None]:
    """Copy every file put in the local store into the moto bucket."""

    def copy() -> None:
        client = boto3.client("s3")
        for key in store.list_keys():
            client.put_object(Bucket=BUCKET, Key=key, Body=store.get(key))

    return copy


@pytest.fixture
def rail_files(
    put_rail_events: Callable[..., None],
    put_arrival_windows: Callable[..., None],
    upload: Callable[[], None],
) -> None:
    """One timed Brown Line arrival at noon on 7 December, and an empty date before it."""
    put_rail_events(date(2026, 12, 6))
    put_arrival_windows(date(2026, 12, 6))
    arrival = {
        "trip_key": "a",
        "stop_sequence": 3,
        "stop_id": "30074",
        "parent_station": "40380",
        "route_id": "Brn",
        "arrival_dt": datetime(2026, 12, 7, 18, 0, 20, tzinfo=UTC),
    }
    put_rail_events(date(2026, 12, 7), arrival)
    window = {
        "trip_key": "a",
        "stop_sequence": 3,
        "last_before": datetime(2026, 12, 7, 18, 0, 0, tzinfo=UTC),
        "first_after": datetime(2026, 12, 7, 18, 0, 40, tzinfo=UTC),
    }
    put_arrival_windows(date(2026, 12, 7), window)
    upload()


@pytest.mark.usefixtures("bucket", "rail_files")
def test_compare_prints_each_outcome_and_the_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_observations(tmp_path, observation_row(OBSERVED))

    assert main(["compare", "--observations", str(path)]) == 0

    out = capsys.readouterr().out
    assert report_value(out, "Observations read") == "1"
    assert report_value(out, "Service dates read") == "2026-12-06, 2026-12-07"
    assert report_value(out, "Longest wait after a clock check") == "12 min 3 s"
    assert report_value(out, "Passed") == "1"
    assert report_value(out, "Matched no event") == "0"
    assert report_value(out, "Median difference") == "10.0 s"
    assert report_value(out, "90th percentile difference") == "10.0 s"
    assert report_value(out, "Timed matches") == "1"
    assert report_value(out, "Stations among them") == "1"
    assert "The check does not pass yet." in out


@pytest.mark.usefixtures("bucket")
def test_compare_exits_1_naming_a_rail_file_not_in_storage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_observations(tmp_path, observation_row(OBSERVED))

    assert main(["compare", "--observations", str(path)]) == EXIT_FAILED

    assert "events/rail/2026-12-06.parquet is not in storage" in capsys.readouterr().err


def test_compare_exits_2_on_an_observation_file_that_is_not_valid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_observations(tmp_path, "1,not-a-uuid,30074,,0,0,0")

    assert main(["compare", "--observations", str(path)]) == EXIT_BAD_INPUT

    assert "line 2: observation_id must be" in capsys.readouterr().err


def test_compare_exits_2_on_an_observation_file_that_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.csv"

    assert main(["compare", "--observations", str(missing)]) == EXIT_BAD_INPUT

    assert f"could not read {missing}" in capsys.readouterr().err


def test_compare_of_a_file_with_no_observations_reads_no_rail_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_observations(tmp_path)

    assert main(["compare", "--observations", str(path)]) == 0

    out = capsys.readouterr().out
    assert report_value(out, "Service dates read") == "none"
    assert report_value(out, "Longest wait after a clock check") == "none"
    assert report_value(out, "Median difference") == "none"
    assert "The check does not pass yet." in out


@pytest.mark.usefixtures("bucket", "rail_files")
def test_compare_shows_a_wait_of_hours_after_a_clock_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wait = timedelta(hours=2, minutes=5, seconds=9)
    path = write_observations(tmp_path, observation_row(OBSERVED, wait))

    assert main(["compare", "--observations", str(path)]) == 0

    assert (
        report_value(capsys.readouterr().out, "Longest wait after a clock check") == "2 h 5 min 9 s"
    )
