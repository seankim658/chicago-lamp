"""Object storage settings, from environment variables and then from .env in the current folder.

Environment variables win over .env, and an empty value counts as unset.
Validation errors never show input values, since the input holds keys. The
public bucket has a key of its own, so a process that writes public files
can't touch the private archive with it, while both buckets share the
account's endpoint and region.
"""

from typing import Self
from urllib.parse import urlsplit

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .s3 import S3Credentials, S3Store, s3_client


class S3Settings(BaseSettings):
    """Settings for the private bucket, shared by every process that writes to it.

    The endpoint is left out for AWS S3. For Cloudflare R2 it is the account's
    https endpoint, and the region is auto.
    """

    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_ignore_empty=True, hide_input_in_errors=True
    )

    lamp_s3_endpoint_url: str | None = None
    lamp_private_bucket: str
    aws_access_key_id: SecretStr
    aws_secret_access_key: SecretStr
    aws_default_region: str

    @model_validator(mode="after")
    def _endpoint_is_https(self) -> Self:
        _check_endpoint(self.lamp_s3_endpoint_url)
        return self

    def credentials(self) -> S3Credentials:
        return S3Credentials(
            self.aws_access_key_id.get_secret_value(),
            self.aws_secret_access_key.get_secret_value(),
        )

    def secrets(self) -> tuple[str, ...]:
        """The values to remove from every log line."""
        credentials = self.credentials()
        return (credentials.access_key_id, credentials.secret_access_key)

    def private_store(self) -> S3Store:
        client = s3_client(self.lamp_s3_endpoint_url, self.credentials(), self.aws_default_region)
        return S3Store(client, self.lamp_private_bucket)


class PublicS3Settings(BaseSettings):
    """Settings for the public bucket, read only by the process that publishes to it."""

    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_ignore_empty=True, hide_input_in_errors=True
    )

    lamp_s3_endpoint_url: str | None = None
    lamp_public_bucket: str
    lamp_public_access_key_id: SecretStr
    lamp_public_secret_access_key: SecretStr
    aws_default_region: str

    @model_validator(mode="after")
    def _endpoint_is_https(self) -> Self:
        _check_endpoint(self.lamp_s3_endpoint_url)
        return self

    def credentials(self) -> S3Credentials:
        return S3Credentials(
            self.lamp_public_access_key_id.get_secret_value(),
            self.lamp_public_secret_access_key.get_secret_value(),
        )

    def secrets(self) -> tuple[str, ...]:
        """The values to remove from every log line."""
        credentials = self.credentials()
        return (credentials.access_key_id, credentials.secret_access_key)

    def public_store(self) -> S3Store:
        client = s3_client(self.lamp_s3_endpoint_url, self.credentials(), self.aws_default_region)
        return S3Store(client, self.lamp_public_bucket)


def _check_endpoint(endpoint_url: str | None) -> None:
    if endpoint_url is None:
        return
    parts = urlsplit(endpoint_url)
    if parts.scheme != "https" or not parts.netloc:
        raise ValueError("LAMP_S3_ENDPOINT_URL must be an https URL")
