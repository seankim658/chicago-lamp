import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import boto3
import pytest
from lamp_publish import cli
from lamp_publish.cli import EXIT_BAD_INPUT, EXIT_FAILED, main
from lamp_schemas import Mode, event_key, trip_coverage_key
from moto import mock_aws

PRIVATE = "chicago-lamp-private"
PUBLIC = "chicago-lamp-public"
PRIVATE_KEY = "private-secret-access-key-0123456789"
PUBLIC_KEY = "public-secret-access-key-0123456789"
STATE_FILE = "state/publish-state.json"
# 9 pm on 16 December in Chicago, so the recent dates are 12 to 14 December.
NOW = datetime(2026, 12, 17, 3, 0, tzinfo=UTC)
RECENT = (date(2026, 12, 12), date(2026, 12, 13), date(2026, 12, 14))


@pytest.fixture(autouse=True)
def storage_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings for moto buckets, run from a folder with no .env, so no test reaches a real one."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LAMP_PRIVATE_BUCKET", PRIVATE)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "private-id")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", PRIVATE_KEY)
    monkeypatch.setenv("LAMP_PUBLIC_BUCKET", PUBLIC)
    monkeypatch.setenv("LAMP_PUBLIC_ACCESS_KEY_ID", "public-id")
    monkeypatch.setenv("LAMP_PUBLIC_SECRET_ACCESS_KEY", PUBLIC_KEY)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    (tmp_path / "state").mkdir()
    monkeypatch.setenv("LAMP_PUBLISH_STATE_FILE", str(tmp_path / STATE_FILE))
    monkeypatch.delenv("LAMP_S3_ENDPOINT_URL", raising=False)
    monkeypatch.delenv("LAMP_BATCH_LOCK_FILE", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    monkeypatch.setattr(cli, "utc_now", lambda: NOW)


@pytest.fixture
def buckets() -> Iterator[None]:
    """Both buckets, with every file of the recent dates inferred privately."""
    with mock_aws():
        client = boto3.client("s3")
        client.create_bucket(Bucket=PRIVATE)
        client.create_bucket(Bucket=PUBLIC)
        for day in RECENT:
            for key in (
                event_key(Mode.BUS, day),
                event_key(Mode.RAIL, day),
                trip_coverage_key(Mode.BUS, day),
            ):
                client.put_object(Bucket=PRIVATE, Key=key, Body=key.encode())
        yield


def public_keys() -> list[str]:
    listed = boto3.client("s3").list_objects_v2(Bucket=PUBLIC).get("Contents", [])
    return sorted(item["Key"] for item in listed)


@pytest.mark.usefixtures("buckets")
def test_a_run_publishes_the_recent_dates_and_records_its_success(tmp_path: Path) -> None:
    assert main(["run"]) == 0

    assert len(public_keys()) == 9
    assert public_keys()[0] == "bus/events/2026-12-12.parquet"
    state = json.loads((tmp_path / STATE_FILE).read_text())
    assert state["dates"] == ["2026-12-12", "2026-12-13", "2026-12-14"]


@pytest.mark.usefixtures("buckets")
def test_a_published_file_is_served_as_parquet_cached_for_an_hour() -> None:
    main(["run"])

    head = boto3.client("s3").head_object(Bucket=PUBLIC, Key="rail/events/2026-12-13.parquet")
    assert head["ContentType"] == "application/vnd.apache.parquet"
    assert head["CacheControl"] == "public, max-age=3600"


@pytest.mark.usefixtures("buckets")
def test_a_run_of_chosen_dates_publishes_them_and_records_nothing(tmp_path: Path) -> None:
    assert main(["run", "--date", "2026-12-13"]) == 0

    assert public_keys() == [
        "bus/events/2026-12-13.parquet",
        "bus/trip_coverage/2026-12-13.parquet",
        "rail/events/2026-12-13.parquet",
    ]
    assert not (tmp_path / STATE_FILE).exists()


@pytest.mark.usefixtures("buckets")
def test_a_run_with_a_missing_file_fails_and_records_nothing(tmp_path: Path) -> None:
    boto3.client("s3").delete_object(Bucket=PRIVATE, Key=event_key(Mode.RAIL, RECENT[0]))

    assert main(["run"]) == EXIT_FAILED

    assert len(public_keys()) == 8
    assert not (tmp_path / STATE_FILE).exists()


def test_the_public_bucket_must_not_be_the_private_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LAMP_PUBLIC_BUCKET", PRIVATE)

    assert main(["run"]) == EXIT_BAD_INPUT

    assert "LAMP_PUBLIC_BUCKET must name a bucket other than LAMP_PRIVATE_BUCKET" in (
        capsys.readouterr().err
    )


def test_a_missing_public_key_is_named_without_showing_the_private_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("LAMP_PUBLIC_SECRET_ACCESS_KEY")

    assert main(["run"]) == EXIT_BAD_INPUT

    error = capsys.readouterr().err
    assert "lamp_public_secret_access_key" in error
    assert PRIVATE_KEY not in error
