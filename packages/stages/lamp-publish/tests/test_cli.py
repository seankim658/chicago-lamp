import json
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import boto3
import pytest
from lamp_publish import cli
from lamp_publish.cli import EXIT_BAD_INPUT, EXIT_FAILED, main
from lamp_publish.manifest import NOTICE
from lamp_publish.manifest_store import ManifestStore
from lamp_schemas import Mode, coverage_key, event_key, trip_coverage_key
from lamp_storage import StorageError
from moto import mock_aws

PRIVATE = "chicago-lamp-private"
PUBLIC = "chicago-lamp-public"
PRIVATE_KEY = "private-secret-access-key-0123456789"
PUBLIC_KEY = "public-secret-access-key-0123456789"
STATE_FILE = "state/publish-state.json"
# 9 pm on 16 December in Chicago, so the recent dates are 12 to 14 December.
NOW = datetime(2026, 12, 17, 3, 0, tzinfo=UTC)
RECENT = (date(2026, 12, 12), date(2026, 12, 13), date(2026, 12, 14))
# The collection dates whose coverage logs the recent dates' hours fall in.
LOGGED = (*RECENT, date(2026, 12, 15))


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
def buckets(
    parquet_file: Callable[[Sequence[str | None]], bytes], empty_coverage_log: bytes
) -> Iterator[None]:
    """Both buckets, with every file of the recent dates inferred privately, and empty logs."""
    log = empty_coverage_log
    inferred = parquet_file(["0.0.0"])
    with mock_aws():
        client = boto3.client("s3")
        client.create_bucket(Bucket=PRIVATE)
        client.create_bucket(Bucket=PUBLIC)
        for day in RECENT:
            for key in (
                event_key(Mode.BUS, day),
                event_key(Mode.RAIL, day),
                trip_coverage_key(Mode.BUS, day),
                trip_coverage_key(Mode.RAIL, day),
            ):
                client.put_object(Bucket=PRIVATE, Key=key, Body=inferred)
        for day in LOGGED:
            client.put_object(Bucket=PRIVATE, Key=coverage_key(day), Body=log)
        yield


EVENT_AND_COVERAGE_PATHS = ("bus/events", "rail/events", "bus/trip_coverage", "rail/trip_coverage")


def public_manifest() -> dict[str, Any]:
    body = boto3.client("s3").get_object(Bucket=PUBLIC, Key="index.json")["Body"].read()
    manifest: dict[str, Any] = json.loads(body)
    return manifest


def listed_paths() -> list[str]:
    return [entry["path"] for entry in public_manifest()["files"]]


def public_keys() -> list[str]:
    listed = boto3.client("s3").list_objects_v2(Bucket=PUBLIC).get("Contents", [])
    return sorted(item["Key"] for item in listed)


@pytest.mark.usefixtures("buckets")
def test_a_run_publishes_the_recent_dates_and_records_its_success(tmp_path: Path) -> None:
    assert main(["run"]) == 0

    assert public_keys() == sorted(
        ["NOTICE.txt", "index.json"]
        + [f"{path}/{day}.parquet" for day in RECENT for path in EVENT_AND_COVERAGE_PATHS]
    )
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
        "NOTICE.txt",
        "bus/events/2026-12-13.parquet",
        "bus/trip_coverage/2026-12-13.parquet",
        "index.json",
        "rail/events/2026-12-13.parquet",
        "rail/trip_coverage/2026-12-13.parquet",
    ]
    assert not (tmp_path / STATE_FILE).exists()


@pytest.mark.usefixtures("buckets")
def test_a_run_with_a_missing_file_fails_and_records_nothing(tmp_path: Path) -> None:
    boto3.client("s3").delete_object(Bucket=PRIVATE, Key=event_key(Mode.RAIL, RECENT[0]))

    assert main(["run"]) == EXIT_FAILED

    assert "rail/events/2026-12-12.parquet" not in public_keys()
    assert "rail/events/2026-12-12.parquet" not in listed_paths()
    assert len(listed_paths()) == 11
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


@pytest.mark.usefixtures("buckets")
def test_a_run_logs_each_feeds_coverage_of_each_date(capsys: pytest.CaptureFixture[str]) -> None:
    main(["run", "--date", "2026-12-13"])

    logged = capsys.readouterr().err
    assert "service date 2026-12-13, bus: bus_vehicles succeeded in 0 of 2880 scheduled polls" in (
        logged
    )
    assert "service date 2026-12-13, rail: train_positions" in logged


@pytest.mark.usefixtures("buckets")
def test_a_run_with_a_missing_coverage_log_fails_and_records_nothing(tmp_path: Path) -> None:
    boto3.client("s3").delete_object(Bucket=PRIVATE, Key=coverage_key(LOGGED[-1]))

    assert main(["run"]) == EXIT_FAILED

    files = {entry["path"]: entry for entry in public_manifest()["files"]}
    assert len(files) == 12
    # Bus hours of the last date run into the collection date whose log is missing.
    assert files["bus/events/2026-12-14.parquet"]["coverage"] is None
    assert files["rail/events/2026-12-14.parquet"]["coverage"] is not None
    assert not (tmp_path / STATE_FILE).exists()


@pytest.mark.usefixtures("buckets")
def test_a_run_lists_each_file_it_published_with_its_coverage_in_the_manifest() -> None:
    main(["run", "--date", "2026-12-13"])

    manifest = public_manifest()
    assert manifest["generated_at"] == "2026-12-17T03:00:00Z"
    assert [entry["path"] for entry in manifest["files"]] == [
        "bus/events/2026-12-13.parquet",
        "bus/trip_coverage/2026-12-13.parquet",
        "rail/events/2026-12-13.parquet",
        "rail/trip_coverage/2026-12-13.parquet",
    ]
    bus_events, bus_trips, rail_events, rail_trips = manifest["files"]
    assert bus_events["rows"] == 1
    assert bus_events["pipeline_version"] == "0.0.0"
    assert bus_events["written_at"] == "2026-12-17T03:00:00Z"
    assert [feed["feed"] for feed in bus_events["coverage"]] == [
        "bus_vehicles",
        "gtfsrt_vehicle_positions",
    ]
    assert bus_events["coverage"][0]["scheduled_polls"] == 2880
    assert [feed["feed"] for feed in rail_events["coverage"]] == [
        "train_positions",
        "gtfsrt_vehicle_positions",
    ]
    assert bus_trips["coverage"] is None
    assert rail_trips["coverage"] is None


@pytest.mark.usefixtures("buckets")
def test_the_manifest_and_notice_are_served_with_a_short_cache_lifetime() -> None:
    main(["run", "--date", "2026-12-13"])

    client = boto3.client("s3")
    manifest = client.head_object(Bucket=PUBLIC, Key="index.json")
    assert manifest["ContentType"] == "application/json"
    assert manifest["CacheControl"] == "public, max-age=300"
    notice = client.get_object(Bucket=PUBLIC, Key="NOTICE.txt")
    assert notice["ContentType"] == "text/plain; charset=utf-8"
    assert notice["CacheControl"] == "public, max-age=300"
    assert notice["Body"].read().decode() == NOTICE + "\n"


@pytest.mark.usefixtures("buckets")
def test_a_later_run_keeps_the_entries_of_dates_it_did_not_publish() -> None:
    main(["run", "--date", "2026-12-13"])
    main(["run", "--date", "2026-12-14"])

    assert [path.split("/")[-1] for path in listed_paths()] == [
        "2026-12-13.parquet",
        "2026-12-13.parquet",
        "2026-12-13.parquet",
        "2026-12-13.parquet",
        "2026-12-14.parquet",
        "2026-12-14.parquet",
        "2026-12-14.parquet",
        "2026-12-14.parquet",
    ]


@pytest.mark.usefixtures("buckets")
def test_a_file_that_fails_again_keeps_its_earlier_entry() -> None:
    main(["run", "--date", "2026-12-13"])
    boto3.client("s3").delete_object(Bucket=PRIVATE, Key=event_key(Mode.RAIL, RECENT[1]))

    assert main(["run", "--date", "2026-12-13"]) == EXIT_FAILED

    assert "rail/events/2026-12-13.parquet" in listed_paths()


@pytest.mark.usefixtures("buckets")
def test_a_manifest_that_cannot_be_read_stops_the_run_and_is_left_alone(
    capsys: pytest.CaptureFixture[str],
) -> None:
    boto3.client("s3").put_object(Bucket=PUBLIC, Key="index.json", Body=b"{damaged")

    assert main(["run"]) == EXIT_FAILED

    assert public_keys() == ["index.json"]
    body = boto3.client("s3").get_object(Bucket=PUBLIC, Key="index.json")["Body"].read()
    assert body == b"{damaged"
    logged = capsys.readouterr().err
    assert "could not read index.json, so nothing was published" in logged
    assert "Run lamp-publish rebuild-manifest to replace it" in logged


@pytest.mark.usefixtures("buckets")
def test_a_run_that_cannot_write_the_manifest_fails_and_records_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(self: ManifestStore, manifest: object) -> None:
        raise StorageError("the bucket refused the write")

    monkeypatch.setattr(ManifestStore, "save", refuse)

    assert main(["run"]) == EXIT_FAILED

    assert not (tmp_path / STATE_FILE).exists()
    assert "could not write index.json or NOTICE.txt" in capsys.readouterr().err


@pytest.mark.usefixtures("buckets")
def test_a_rebuilt_manifest_replaces_a_damaged_one_and_runs_publish_again() -> None:
    main(["run", "--date", "2026-12-13"])
    listed = public_manifest()["files"]
    boto3.client("s3").put_object(Bucket=PUBLIC, Key="index.json", Body=b"{damaged")

    assert main(["rebuild-manifest"]) == 0

    rebuilt = public_manifest()["files"]
    assert [entry["path"] for entry in rebuilt] == [entry["path"] for entry in listed]
    for before, after in zip(listed, rebuilt, strict=True):
        assert {**after, "written_at": None} == {**before, "written_at": None}
    assert main(["run", "--date", "2026-12-14"]) == 0
    assert len(listed_paths()) == 8


@pytest.mark.usefixtures("buckets")
def test_a_rebuild_never_records_a_success(tmp_path: Path) -> None:
    main(["run", "--date", "2026-12-13"])

    assert main(["rebuild-manifest"]) == 0

    assert not (tmp_path / STATE_FILE).exists()
