"""Settings for publishing, which reads the private bucket and writes the public one.

Each bucket is opened with its own key. The two buckets must be different,
so publishing can never make private files public by writing beside them.
"""

from dataclasses import dataclass
from pathlib import Path

from lamp_storage import PublicS3Settings, S3Settings, S3Store
from pydantic_settings import BaseSettings, SettingsConfigDict


class SameBucketError(ValueError):
    """The public bucket named is the private one."""


class PublishSettings(BaseSettings):
    """Publishing's own local files."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    lamp_publish_state_file: Path
    lamp_batch_lock_file: Path | None = None


@dataclass(frozen=True)
class Settings:
    """Every setting publishing reads, for both buckets and its local files."""

    private: S3Settings
    public: PublicS3Settings
    local: PublishSettings

    def __post_init__(self) -> None:
        if self.private.lamp_private_bucket == self.public.lamp_public_bucket:
            raise SameBucketError(
                "LAMP_PUBLIC_BUCKET must name a bucket other than LAMP_PRIVATE_BUCKET, "
                f"got {self.public.lamp_public_bucket!r} for both"
            )

    def secrets(self) -> tuple[str, ...]:
        """The values to remove from every log line."""
        return (*self.private.secrets(), *self.public.secrets())

    def private_store(self) -> S3Store:
        return self.private.private_store()

    def public_store(self) -> S3Store:
        return self.public.public_store()
