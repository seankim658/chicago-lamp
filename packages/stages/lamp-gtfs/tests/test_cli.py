from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import boto3
import httpx
import pytest
from lamp_gtfs import cli
from lamp_gtfs.cli import EXIT_BAD_INPUT, EXIT_FAILED, main
from moto import mock_aws

MakeFeed = Callable[..., bytes]

BUCKET = "chicago-lamp-private"
STORAGE_KEY = "gtfs-secret-access-key-0123456789"
NOW = datetime(2026, 11, 28, 23, 0, tzinfo=UTC)


@pytest.fixture
def bucket(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A moto bucket, the storage settings and a state folder, run from a folder with no .env."""
    monkeypatch.chdir(tmp_path)
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setenv("LAMP_PRIVATE_BUCKET", BUCKET)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", STORAGE_KEY)
    monkeypatch.setenv("LAMP_GTFS_STATE_DIR", str(state))
    monkeypatch.delenv("LAMP_S3_ENDPOINT_URL", raising=False)
    monkeypatch.setattr(cli, "utc_now", lambda: NOW)
    with mock_aws():
        boto3.client("s3").create_bucket(Bucket=BUCKET)
        yield state


def bucket_keys() -> list[str]:
    listing = boto3.client("s3").list_objects_v2(Bucket=BUCKET)
    return sorted(item["Key"] for item in listing.get("Contents", []))


def serve(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> None:
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(cli, "schedule_client", lambda: httpx.Client(transport=transport))


@pytest.mark.usefixtures("bucket")
def test_fetch_stores_the_zip_and_its_sighting(
    monkeypatch: pytest.MonkeyPatch, make_feed: MakeFeed, capsys: pytest.CaptureFixture[str]
) -> None:
    serve(monkeypatch, lambda request: httpx.Response(200, content=make_feed()))

    assert main(["fetch"]) == 0

    keys = bucket_keys()
    assert len(keys) == 2
    assert keys[0].startswith("gtfs/")
    assert keys[0].endswith(".zip")
    assert keys[1].startswith("gtfs/seen/2026-11-28/")
    assert "stored a new GTFS version" in capsys.readouterr().err


def test_a_failed_fetch_exits_1_and_keeps_the_secret_out_of_the_log(
    bucket: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve(monkeypatch, lambda request: httpx.Response(503, text=STORAGE_KEY))

    assert main(["fetch"]) == EXIT_FAILED

    error = capsys.readouterr().err
    assert "the GTFS fetch failed" in error
    assert STORAGE_KEY not in error
    assert list(bucket.iterdir()) == []


def test_fetch_names_its_missing_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("LAMP_GTFS_STATE_DIR", raising=False)
    monkeypatch.delenv("LAMP_PRIVATE_BUCKET", raising=False)

    assert main(["fetch"]) == EXIT_BAD_INPUT

    error = capsys.readouterr().err
    assert "lamp_gtfs_state_dir" in error
    assert "lamp_private_bucket" in error


@pytest.mark.usefixtures("bucket")
def test_import_stores_a_saved_zip_as_seen_on_its_date(
    tmp_path: Path, make_feed: MakeFeed, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = tmp_path / "saved.zip"
    saved.write_bytes(make_feed())

    assert main(["import", str(saved), "--date", "2026-11-27"]) == 0

    assert bucket_keys()[1].startswith("gtfs/seen/2026-11-27/")
    assert "recorded as seen on 2026-11-27" in capsys.readouterr().err


@pytest.mark.usefixtures("bucket")
def test_import_needs_no_state_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, make_feed: MakeFeed
) -> None:
    monkeypatch.delenv("LAMP_GTFS_STATE_DIR")
    saved = tmp_path / "saved.zip"
    saved.write_bytes(make_feed())

    assert main(["import", str(saved), "--date", "2026-11-27"]) == 0


@pytest.mark.usefixtures("bucket")
def test_import_refuses_a_date_after_today_in_chicago(
    tmp_path: Path, make_feed: MakeFeed, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = tmp_path / "saved.zip"
    saved.write_bytes(make_feed())

    assert main(["import", str(saved), "--date", "2026-11-29"]) == EXIT_BAD_INPUT

    assert "after today in Chicago" in capsys.readouterr().err
    assert bucket_keys() == []


@pytest.mark.usefixtures("bucket")
def test_import_of_a_file_that_is_not_a_feed_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = tmp_path / "saved.zip"
    saved.write_bytes(b"not a zip")

    assert main(["import", str(saved), "--date", "2026-11-27"]) == EXIT_FAILED

    assert "not a zip" in capsys.readouterr().err
    assert bucket_keys() == []


@pytest.mark.usefixtures("bucket")
def test_import_of_a_missing_file_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["import", str(tmp_path / "absent.zip"), "--date", "2026-11-27"]) == EXIT_FAILED

    assert "could not import" in capsys.readouterr().err


def test_import_refuses_a_date_that_is_not_a_date(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main(["import", "saved.zip", "--date", "27/11/2026"])

    assert caught.value.code == EXIT_BAD_INPUT
    assert "is not a date like 2026-11-27" in capsys.readouterr().err
