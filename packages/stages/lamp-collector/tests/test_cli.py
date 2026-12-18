import io
import logging
import os
import signal
from collections.abc import Iterator
from pathlib import Path

import boto3
import httpx
import pytest
from lamp_collector import cli
from lamp_collector.cli import (
    EXIT_BAD_SETTINGS,
    EXIT_NOT_REPORTED,
    EXIT_UNHEALTHY,
    EXIT_UPLOAD_FAILED,
    main,
    stop_on_signals,
)
from lamp_collector.health import HealthCheck
from lamp_collector.logs import configure_logging
from lamp_collector.settings import Settings
from lamp_storage import LocalStore, configure_storage_logging
from moto import mock_aws

BUS_KEY = "Bus0Key0Bus0Key0Bus0Key0B"
TRAIN_KEY = "train0key0train0key0train0key012"
PING_URL = "https://hc-ping.example/4f1c0de0-secret-check-id"


@pytest.fixture
def no_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run from an empty folder, so there is no .env, with no settings in the environment."""
    monkeypatch.chdir(tmp_path)
    for variable in (
        "CTA_BUS_KEY",
        "CTA_TRAIN_KEY",
        "CTA_GTFSRT_KEY",
        "LAMP_BUFFER_DIR",
        "LAMP_HEALTH_PING_URL",
        "LAMP_GTFS_PING_URL",
        "LAMP_COMPACT_PING_URL",
        "LAMP_INFER_PING_URL",
        "LAMP_PUBLISH_PING_URL",
        "LAMP_GTFS_STATE_FILE",
        "LAMP_COMPACT_STATE_FILE",
        "LAMP_INFER_STATE_FILE",
        "LAMP_PUBLISH_STATE_FILE",
    ):
        monkeypatch.delenv(variable, raising=False)


@pytest.fixture
def log(monkeypatch: pytest.MonkeyPatch) -> Iterator[io.StringIO]:
    """Send the command's log to a string, then put the root logger back as it was."""
    root = logging.getLogger()
    saved_handlers, saved_level = list(root.handlers), root.level
    stream = io.StringIO()
    monkeypatch.setattr(cli, "configure_logging", lambda keys: configure_logging(keys, stream))
    yield stream
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)


@pytest.fixture
def empty_buffer(no_settings: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    buffer = tmp_path / "buffer"
    buffer.mkdir()
    monkeypatch.setenv("CTA_BUS_KEY", BUS_KEY)
    monkeypatch.setenv("CTA_TRAIN_KEY", TRAIN_KEY)
    monkeypatch.setenv("LAMP_BUFFER_DIR", str(buffer))
    monkeypatch.setenv("LAMP_GTFS_STATE_FILE", str(tmp_path / "gtfs" / "fetch-state.json"))
    return buffer


@pytest.fixture
def saved_handlers() -> Iterator[None]:
    saved = {number: signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)}
    yield
    for number, handler in saved.items():
        signal.signal(number, handler)


@pytest.mark.usefixtures("no_settings")
def test_run_with_missing_settings_names_them_and_shows_no_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CTA_BUS_KEY", BUS_KEY)

    assert main(["run"]) == EXIT_BAD_SETTINGS

    error = capsys.readouterr().err
    assert "cta_train_key" in error
    assert "lamp_buffer_dir" in error
    assert BUS_KEY not in error


def test_a_command_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main([])

    assert caught.value.code == 2
    assert "run" in capsys.readouterr().err


@pytest.mark.usefixtures("saved_handlers")
@pytest.mark.parametrize("signal_number", [signal.SIGTERM, signal.SIGINT])
def test_a_stop_signal_stops_the_collector(signal_number: signal.Signals) -> None:
    stops: list[None] = []
    stop_on_signals(lambda: stops.append(None))

    os.kill(os.getpid(), signal_number)

    assert stops == [None]


def test_health_on_a_buffer_with_no_polls_names_each_feed(
    empty_buffer: Path, log: io.StringIO
) -> None:
    assert main(["health"]) == EXIT_UNHEALTHY

    text = log.getvalue()
    assert "bus_vehicles: no successful poll in the last 10 minutes" in text
    assert "train_positions: no successful poll in the last 10 minutes" in text


def test_health_names_a_malformed_gtfs_realtime_key_without_showing_it(
    empty_buffer: Path, log: io.StringIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CTA_GTFSRT_KEY", "gtfsrt-key-with-dashes")

    assert main(["health"]) == EXIT_UNHEALTHY

    text = log.getvalue()
    assert "CTA_GTFSRT_KEY must be 16 or more letters and digits only" in text
    assert "gtfsrt_vehicle_positions" not in text
    assert "gtfsrt-key-with-dashes" not in text


@pytest.mark.usefixtures("no_settings")
def test_run_logs_a_skipped_gtfs_realtime_key_as_an_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("CTA_BUS_KEY", BUS_KEY)
    monkeypatch.setenv("CTA_TRAIN_KEY", TRAIN_KEY)
    monkeypatch.setenv("CTA_GTFSRT_KEY", "short")

    cli.log_skipped_gtfsrt_key(Settings())

    assert [record.levelno for record in caplog.records] == [logging.ERROR]
    assert "GTFS-Realtime feeds are skipped" in caplog.text


@pytest.mark.usefixtures("no_settings")
def test_run_logs_nothing_about_a_well_formed_gtfs_realtime_key(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("CTA_BUS_KEY", BUS_KEY)
    monkeypatch.setenv("CTA_TRAIN_KEY", TRAIN_KEY)
    monkeypatch.setenv("CTA_GTFSRT_KEY", "gtfsrt0key0gtfsrt0key0gtfsrt0k")

    cli.log_skipped_gtfsrt_key(Settings())

    assert caplog.records == []


def test_health_names_a_gtfs_fetch_that_never_succeeded(
    empty_buffer: Path, log: io.StringIO
) -> None:
    assert main(["health"]) == EXIT_UNHEALTHY

    assert "gtfs: no fetch has succeeded, since" in log.getvalue()


def test_health_is_quiet_about_a_recent_gtfs_fetch(
    empty_buffer: Path, log: io.StringIO, tmp_path: Path
) -> None:
    state = tmp_path / "gtfs" / "fetch-state.json"
    state.parent.mkdir()
    state.write_text("{}\n")

    main(["health"])

    assert "gtfs:" not in log.getvalue()


def test_health_reports_its_problems_to_the_ping_url(
    empty_buffer: Path, log: io.StringIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[httpx.Request] = []

    def switch(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, text="OK")

    monkeypatch.setenv("LAMP_HEALTH_PING_URL", PING_URL)
    monkeypatch.setattr(
        cli, "heartbeat_client", lambda: httpx.Client(transport=httpx.MockTransport(switch))
    )

    assert main(["health"]) == EXIT_UNHEALTHY

    [request] = sent
    assert str(request.url) == f"{PING_URL}/fail"
    assert b"bus_vehicles" in request.content


def test_health_that_cannot_report_says_so_without_the_url(
    empty_buffer: Path, log: io.StringIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    monkeypatch.setenv("LAMP_HEALTH_PING_URL", PING_URL)
    monkeypatch.setattr(
        cli, "heartbeat_client", lambda: httpx.Client(transport=httpx.MockTransport(refuse))
    )

    assert main(["health"]) == EXIT_NOT_REPORTED

    text = log.getvalue()
    assert "the result was not reported" in text
    assert "secret-check-id" not in text


def test_health_watches_compaction_only_once_its_state_file_is_set(
    empty_buffer: Path, log: io.StringIO, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main(["health"])
    assert "compact:" not in log.getvalue()

    monkeypatch.setenv("LAMP_COMPACT_STATE_FILE", str(tmp_path / "compact-state.json"))
    main(["health"])
    assert "compact: no nightly run has succeeded, since" in log.getvalue()


def test_health_watches_inference_only_once_its_state_file_is_set(
    empty_buffer: Path, log: io.StringIO, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main(["health"])
    assert "infer:" not in log.getvalue()

    monkeypatch.setenv("LAMP_INFER_STATE_FILE", str(tmp_path / "infer-state.json"))
    main(["health"])
    assert "infer: no nightly run has succeeded, since" in log.getvalue()


def test_health_watches_publishing_only_once_its_state_file_is_set(
    empty_buffer: Path, log: io.StringIO, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main(["health"])
    assert "publish:" not in log.getvalue()

    monkeypatch.setenv("LAMP_PUBLISH_STATE_FILE", str(tmp_path / "publish-state.json"))
    main(["health"])
    assert "publish: no nightly run has succeeded, since" in log.getvalue()


def test_health_sends_publishing_to_its_own_check(
    empty_buffer: Path, log: io.StringIO, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: dict[str, bytes] = {}

    def switch(request: httpx.Request) -> httpx.Response:
        sent[str(request.url)] = request.content
        return httpx.Response(200, text="OK")

    monkeypatch.setenv("LAMP_HEALTH_PING_URL", PING_URL)
    monkeypatch.setenv("LAMP_PUBLISH_PING_URL", f"{PING_URL}-publish")
    monkeypatch.setenv("LAMP_PUBLISH_STATE_FILE", str(tmp_path / "publish-state.json"))
    monkeypatch.setattr(
        cli, "heartbeat_client", lambda: httpx.Client(transport=httpx.MockTransport(switch))
    )

    assert main(["health"]) == EXIT_UNHEALTHY

    assert sent.keys() == {f"{PING_URL}/fail", f"{PING_URL}-publish/fail"}
    assert b"publish:" not in sent[f"{PING_URL}/fail"]
    assert sent[f"{PING_URL}-publish/fail"].startswith(b"publish: no nightly run")


def test_health_sends_inference_to_its_own_check(
    empty_buffer: Path, log: io.StringIO, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: dict[str, bytes] = {}

    def switch(request: httpx.Request) -> httpx.Response:
        sent[str(request.url)] = request.content
        return httpx.Response(200, text="OK")

    monkeypatch.setenv("LAMP_HEALTH_PING_URL", PING_URL)
    monkeypatch.setenv("LAMP_INFER_PING_URL", f"{PING_URL}-infer")
    monkeypatch.setenv("LAMP_INFER_STATE_FILE", str(tmp_path / "infer-state.json"))
    monkeypatch.setattr(
        cli, "heartbeat_client", lambda: httpx.Client(transport=httpx.MockTransport(switch))
    )

    assert main(["health"]) == EXIT_UNHEALTHY

    assert sent.keys() == {f"{PING_URL}/fail", f"{PING_URL}-infer/fail"}
    assert b"infer:" not in sent[f"{PING_URL}/fail"]
    assert sent[f"{PING_URL}-infer/fail"].startswith(b"infer: no nightly run")


def test_health_sends_each_stage_to_its_own_check_and_the_rest_to_the_host(
    empty_buffer: Path, log: io.StringIO, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: dict[str, bytes] = {}

    def switch(request: httpx.Request) -> httpx.Response:
        sent[str(request.url)] = request.content
        return httpx.Response(200, text="OK")

    monkeypatch.setenv("LAMP_HEALTH_PING_URL", PING_URL)
    monkeypatch.setenv("LAMP_COMPACT_PING_URL", f"{PING_URL}-compact")
    monkeypatch.setenv("LAMP_COMPACT_STATE_FILE", str(tmp_path / "compact-state.json"))
    monkeypatch.setattr(
        cli, "heartbeat_client", lambda: httpx.Client(transport=httpx.MockTransport(switch))
    )

    assert main(["health"]) == EXIT_UNHEALTHY

    assert sent.keys() == {f"{PING_URL}/fail", f"{PING_URL}-compact/fail"}
    assert b"gtfs: no fetch" in sent[f"{PING_URL}/fail"]
    assert b"compact:" not in sent[f"{PING_URL}/fail"]
    assert sent[f"{PING_URL}-compact/fail"].startswith(b"compact: no nightly run")


def test_health_sends_every_report_even_after_one_fails(
    empty_buffer: Path, log: io.StringIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []

    def refuse_the_host(request: httpx.Request) -> httpx.Response:
        sent.append(str(request.url))
        return httpx.Response(503 if "gtfs" not in str(request.url) else 200)

    monkeypatch.setenv("LAMP_HEALTH_PING_URL", PING_URL)
    monkeypatch.setenv("LAMP_GTFS_PING_URL", f"{PING_URL}-gtfs")
    monkeypatch.setattr(
        cli,
        "heartbeat_client",
        lambda: httpx.Client(transport=httpx.MockTransport(refuse_the_host)),
    )

    assert main(["health"]) == EXIT_NOT_REPORTED

    assert sent == [f"{PING_URL}/fail", f"{PING_URL}-gtfs/fail"]
    assert "LAMP_HEALTH_PING_URL: HTTPStatusError" in log.getvalue()


@pytest.mark.usefixtures("no_settings")
def test_health_with_missing_settings_exits_as_bad_settings() -> None:
    assert main(["health"]) == EXIT_BAD_SETTINGS


UPLOADER_VARIABLES = (
    "LAMP_S3_ENDPOINT_URL",
    "LAMP_PRIVATE_BUCKET",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_DEFAULT_REGION",
    "AWS_PROFILE",
    "AWS_ENDPOINT_URL",
)
UPLOAD_BUCKET = "lamp-test"
STORAGE_KEY = "uploader-secret-access-key-0123456789"
UPLOAD_RAW_KEY = "raw/bus_vehicles/2026-11-27/20261127T150000Z-00-1.json.gz"
# Named for a poll years ago, so its copy can be deleted as soon as it is uploaded.
OLD_RAW_KEY = "raw/bus_vehicles/2020-01-01/20200101T150000Z-00-1.json.gz"


@pytest.fixture
def upload_log(monkeypatch: pytest.MonkeyPatch) -> Iterator[io.StringIO]:
    """Send the upload command's log to a string, then put the root logger back as it was."""
    root = logging.getLogger()
    saved_handlers, saved_level = list(root.handlers), root.level
    stream = io.StringIO()
    monkeypatch.setattr(
        cli,
        "configure_storage_logging",
        lambda secrets: configure_storage_logging(secrets, stream),
    )
    yield stream
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)


@pytest.fixture
def upload_bucket(
    no_settings: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """A buffer and a moto bucket, with every uploader setting but no CTA keys."""
    for variable in UPLOADER_VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    buffer = tmp_path / "buffer"
    buffer.mkdir()
    monkeypatch.setenv("LAMP_BUFFER_DIR", str(buffer))
    monkeypatch.setenv("LAMP_PRIVATE_BUCKET", UPLOAD_BUCKET)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", STORAGE_KEY)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    with mock_aws():
        boto3.client("s3").create_bucket(Bucket=UPLOAD_BUCKET)
        yield buffer


@pytest.mark.usefixtures("upload_log")
def test_upload_copies_the_buffer_to_the_bucket(upload_bucket: Path) -> None:
    LocalStore(upload_bucket).put(UPLOAD_RAW_KEY, b"raw body")

    assert main(["upload"]) == 0

    stored = boto3.client("s3").get_object(Bucket=UPLOAD_BUCKET, Key=UPLOAD_RAW_KEY)
    assert stored["Body"].read() == b"raw body"


@pytest.mark.usefixtures("upload_log")
def test_upload_deletes_a_copy_over_a_week_old_once_it_is_uploaded(upload_bucket: Path) -> None:
    LocalStore(upload_bucket).put(OLD_RAW_KEY, b"raw body")

    assert main(["upload"]) == 0

    stored = boto3.client("s3").get_object(Bucket=UPLOAD_BUCKET, Key=OLD_RAW_KEY)
    assert stored["Body"].read() == b"raw body"
    assert not LocalStore(upload_bucket).exists(OLD_RAW_KEY)


def test_upload_with_no_delete_keeps_every_copy_and_says_what_it_would_delete(
    upload_bucket: Path, upload_log: io.StringIO
) -> None:
    LocalStore(upload_bucket).put(OLD_RAW_KEY, b"raw body")

    assert main(["upload", "--no-delete"]) == 0

    assert LocalStore(upload_bucket).exists(OLD_RAW_KEY)
    assert "would delete 1 buffered copy in raw/bus_vehicles/2020-01-01/" in upload_log.getvalue()


def test_upload_that_fails_exits_1_and_keeps_the_secret_out_of_the_log(
    upload_bucket: Path, upload_log: io.StringIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    LocalStore(upload_bucket).put(UPLOAD_RAW_KEY, b"raw body")
    monkeypatch.setenv("LAMP_PRIVATE_BUCKET", "no-such-bucket")

    assert main(["upload"]) == EXIT_UPLOAD_FAILED

    assert "NoSuchBucket" in upload_log.getvalue()
    assert STORAGE_KEY not in upload_log.getvalue()


@pytest.mark.usefixtures("no_settings")
def test_upload_needs_no_cta_keys_and_names_its_missing_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for variable in UPLOADER_VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", STORAGE_KEY)

    assert main(["upload"]) == EXIT_BAD_SETTINGS

    error = capsys.readouterr().err
    assert "lamp_private_bucket" in error
    assert "cta_bus_key" not in error
    assert STORAGE_KEY not in error


def test_a_healthy_host_names_each_stage_it_watched(
    empty_buffer: Path, log: io.StringIO, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(HealthCheck, "problems", lambda _self, _now: [])
    for stage in ("gtfs", "compact", "infer", "publish"):
        state = tmp_path / f"{stage}-state.json"
        state.write_text("{}\n")
        monkeypatch.setenv(f"LAMP_{stage.upper()}_STATE_FILE", str(state))

    assert main(["health"]) == 0

    assert (
        "a GTFS fetch succeeded in the last 24 hours, "
        "a nightly compaction succeeded in the last 26 hours, "
        "a nightly inference succeeded in the last 26 hours, "
        "and a nightly publishing run succeeded in the last 26 hours"
    ) in log.getvalue()
