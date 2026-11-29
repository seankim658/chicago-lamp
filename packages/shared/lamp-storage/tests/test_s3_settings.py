from collections.abc import Iterator
from pathlib import Path

import boto3
import pytest
from lamp_storage import S3Settings
from moto import mock_aws
from pydantic import ValidationError

ACCESS_KEY_ID = "storage-access-key-id"
STORAGE_KEY = "storage-secret-access-key-0123456789"
ENDPOINT = "https://0123abcd.r2.cloudflarestorage.com"
BUCKET = "chicago-lamp-private"


@pytest.fixture
def settings_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every storage setting in the environment, run from a folder with no .env."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LAMP_S3_ENDPOINT_URL", ENDPOINT)
    monkeypatch.setenv("LAMP_PRIVATE_BUCKET", BUCKET)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", ACCESS_KEY_ID)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", STORAGE_KEY)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "auto")


@pytest.fixture
def aws_bucket(settings_env: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A moto bucket under the configured name, reached without an endpoint."""
    monkeypatch.delenv("LAMP_S3_ENDPOINT_URL")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    with mock_aws():
        boto3.client("s3").create_bucket(Bucket=BUCKET)
        yield


@pytest.mark.usefixtures("settings_env")
def test_the_settings_are_read_from_the_environment() -> None:
    settings = S3Settings()

    assert settings.lamp_s3_endpoint_url == ENDPOINT
    assert settings.lamp_private_bucket == BUCKET
    assert settings.credentials().secret_access_key == STORAGE_KEY


def test_the_settings_are_read_from_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for variable in ("LAMP_S3_ENDPOINT_URL", "LAMP_PRIVATE_BUCKET", "AWS_DEFAULT_REGION"):
        monkeypatch.delenv(variable, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(f"LAMP_PRIVATE_BUCKET={BUCKET}\nAWS_DEFAULT_REGION=auto\n")

    assert S3Settings(_env_file=env_file).lamp_private_bucket == BUCKET


@pytest.mark.usefixtures("settings_env")
def test_the_endpoint_may_be_left_out_for_aws(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LAMP_S3_ENDPOINT_URL")

    assert S3Settings().lamp_s3_endpoint_url is None


@pytest.mark.usefixtures("settings_env")
def test_an_empty_endpoint_counts_as_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAMP_S3_ENDPOINT_URL", "")

    assert S3Settings().lamp_s3_endpoint_url is None


@pytest.mark.usefixtures("settings_env")
def test_an_endpoint_that_is_not_https_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAMP_S3_ENDPOINT_URL", "http://0123abcd.r2.cloudflarestorage.com")

    with pytest.raises(ValidationError, match="LAMP_S3_ENDPOINT_URL must be an https URL"):
        S3Settings()


@pytest.mark.usefixtures("settings_env")
def test_a_missing_secret_key_is_named_without_showing_the_other_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY")

    with pytest.raises(ValidationError) as caught:
        S3Settings()

    assert "aws_secret_access_key" in str(caught.value)
    assert ACCESS_KEY_ID not in str(caught.value)


@pytest.mark.usefixtures("settings_env")
def test_the_secrets_to_remove_from_logs_are_the_key_pair() -> None:
    assert set(S3Settings().secrets()) == {ACCESS_KEY_ID, STORAGE_KEY}


@pytest.mark.usefixtures("aws_bucket")
def test_the_private_store_writes_to_the_configured_bucket() -> None:
    S3Settings().private_store().put_new("probe/a", b"x")

    assert boto3.client("s3").get_object(Bucket=BUCKET, Key="probe/a")["Body"].read() == b"x"
