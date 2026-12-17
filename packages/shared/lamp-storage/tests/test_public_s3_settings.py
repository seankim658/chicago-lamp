from collections.abc import Iterator
from pathlib import Path

import boto3
import pytest
from lamp_storage import PublicS3Settings
from moto import mock_aws
from pydantic import ValidationError

PUBLIC_KEY_ID = "public-access-key-id"
PUBLIC_KEY = "public-secret-access-key-0123456789"
PRIVATE_KEY_ID = "private-access-key-id"
PRIVATE_KEY = "private-secret-access-key-0123456789"
ENDPOINT = "https://0123abcd.r2.cloudflarestorage.com"
BUCKET = "chicago-lamp-public"


@pytest.fixture
def settings_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every storage setting, private key included, run from a folder with no .env."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LAMP_S3_ENDPOINT_URL", ENDPOINT)
    monkeypatch.setenv("LAMP_PUBLIC_BUCKET", BUCKET)
    monkeypatch.setenv("LAMP_PUBLIC_ACCESS_KEY_ID", PUBLIC_KEY_ID)
    monkeypatch.setenv("LAMP_PUBLIC_SECRET_ACCESS_KEY", PUBLIC_KEY)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", PRIVATE_KEY_ID)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", PRIVATE_KEY)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "auto")


@pytest.fixture
def aws_bucket(settings_env: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A moto bucket under the public name, reached without an endpoint."""
    monkeypatch.delenv("LAMP_S3_ENDPOINT_URL")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    with mock_aws():
        boto3.client("s3").create_bucket(Bucket=BUCKET)
        yield


@pytest.mark.usefixtures("settings_env")
def test_the_public_settings_use_the_public_key_not_the_private_one() -> None:
    settings = PublicS3Settings()

    assert settings.lamp_public_bucket == BUCKET
    assert settings.credentials().access_key_id == PUBLIC_KEY_ID
    assert settings.credentials().secret_access_key == PUBLIC_KEY


@pytest.mark.usefixtures("settings_env")
def test_the_public_settings_share_the_private_endpoint() -> None:
    assert PublicS3Settings().lamp_s3_endpoint_url == ENDPOINT


@pytest.mark.usefixtures("settings_env")
def test_an_endpoint_that_is_not_https_is_refused_for_the_public_bucket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LAMP_S3_ENDPOINT_URL", "http://0123abcd.r2.cloudflarestorage.com")

    with pytest.raises(ValidationError, match="LAMP_S3_ENDPOINT_URL must be an https URL"):
        PublicS3Settings()


@pytest.mark.usefixtures("settings_env")
def test_a_missing_public_key_is_named_without_showing_the_other_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LAMP_PUBLIC_SECRET_ACCESS_KEY")

    with pytest.raises(ValidationError) as caught:
        PublicS3Settings()

    assert "lamp_public_secret_access_key" in str(caught.value)
    assert PUBLIC_KEY_ID not in str(caught.value)


@pytest.mark.usefixtures("settings_env")
def test_the_secrets_to_remove_from_logs_are_the_public_key_pair() -> None:
    assert set(PublicS3Settings().secrets()) == {PUBLIC_KEY_ID, PUBLIC_KEY}


@pytest.mark.usefixtures("aws_bucket")
def test_the_public_store_writes_to_the_public_bucket() -> None:
    PublicS3Settings().public_store().put_new("probe/a", b"x")

    assert boto3.client("s3").get_object(Bucket=BUCKET, Key="probe/a")["Body"].read() == b"x"
