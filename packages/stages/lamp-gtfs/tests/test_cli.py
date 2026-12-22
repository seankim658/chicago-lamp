import fcntl
import hashlib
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


@pytest.fixture(autouse=True)
def _no_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run from a folder with no .env, so no test reads the developer's own settings."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def bucket(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A moto bucket, the storage settings and a state folder."""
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
    assert keys[0].startswith("gtfs/")
    assert keys[0].endswith(".zip")
    assert keys[1].startswith("gtfs/seen/2026-11-28/")
    sha256 = keys[0].removeprefix("gtfs/").removesuffix(".zip")
    tables = [key for key in keys if key.startswith(f"gtfs/tables/{sha256}/")]
    assert f"gtfs/tables/{sha256}/trips.parquet" in tables
    assert keys == sorted([keys[0], keys[1], "gtfs/service_dates.parquet", *tables])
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

    keys = bucket_keys()
    assert keys[1].startswith("gtfs/seen/2026-11-27/")
    assert keys[-1].endswith("/trips.parquet")
    assert "recorded as seen on 2026-11-27" in capsys.readouterr().err


@pytest.mark.usefixtures("bucket")
def test_tables_writes_every_stored_version_that_lacks_them(
    make_feed: MakeFeed, capsys: pytest.CaptureFixture[str]
) -> None:
    s3 = boto3.client("s3")
    for marker in ("one", "two"):
        s3.put_object(
            Bucket=BUCKET, Key=f"gtfs/{marker_hash(marker)}.zip", Body=make_feed(marker=marker)
        )

    assert main(["tables"]) == 0

    trips = [key for key in bucket_keys() if key.endswith("/trips.parquet")]
    assert len(trips) == 2
    assert "gtfs/service_dates.parquet" in bucket_keys()
    assert "checked 2 GTFS versions, 0 failed" in capsys.readouterr().err


@pytest.mark.usefixtures("bucket")
def test_tables_exits_1_when_a_version_fails_and_still_writes_the_rest(
    make_feed: MakeFeed, capsys: pytest.CaptureFixture[str]
) -> None:
    s3 = boto3.client("s3")
    s3.put_object(Bucket=BUCKET, Key=f"gtfs/{marker_hash('good')}.zip", Body=make_feed())
    broken = make_feed(marker="ragged,row")
    s3.put_object(Bucket=BUCKET, Key=f"gtfs/{marker_hash('broken')}.zip", Body=broken)

    assert main(["tables"]) == EXIT_FAILED

    keys = bucket_keys()
    assert f"gtfs/tables/{marker_hash('good')}/trips.parquet" in keys
    assert "gtfs/service_dates.parquet" not in keys
    assert "1 failed" in capsys.readouterr().err


def marker_hash(marker: str) -> str:
    """A made-up SHA-256 for a stored zip, since the tables command trusts the key."""
    return hashlib.sha256(marker.encode()).hexdigest()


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


def lock_is_held(path: Path) -> bool:
    """Whether the batch lock is held, by trying to take it through a second open file."""
    with path.open("a", encoding="utf-8") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


@pytest.mark.usefixtures("bucket")
def test_fetch_holds_the_batch_lock_while_it_downloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, make_feed: MakeFeed
) -> None:
    lock = tmp_path / "batch.lock"
    monkeypatch.setenv("LAMP_BATCH_LOCK_FILE", str(lock))
    held: list[bool] = []

    def handler(request: httpx.Request) -> httpx.Response:
        held.append(lock_is_held(lock))
        return httpx.Response(200, content=make_feed())

    serve(monkeypatch, handler)

    assert main(["fetch"]) == 0

    assert held == [True]
    assert not lock_is_held(lock)


@pytest.mark.usefixtures("bucket")
@pytest.mark.parametrize(
    "command", [["fetch"], ["tables"], ["import", "saved.zip", "--date", "2026-11-27"]]
)
def test_a_batch_lock_that_cannot_be_opened_exits_2_before_any_work(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_feed: MakeFeed,
    command: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "saved.zip").write_bytes(make_feed())
    lock = tmp_path / "missing" / "batch.lock"
    monkeypatch.setenv("LAMP_BATCH_LOCK_FILE", str(lock))
    serve(monkeypatch, lambda request: httpx.Response(200, content=make_feed()))

    assert main(command) == EXIT_BAD_INPUT

    assert bucket_keys() == []
    assert f"can't open the batch lock {lock}" in capsys.readouterr().err
