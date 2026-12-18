"""Collector settings, from environment variables and then from .env in the current folder.

Environment variables win over .env, and an empty value counts as unset.
Validation errors never show input values, since the input holds keys. A
malformed GTFS-Realtime key is not an error. It is left out, so its feeds are
skipped and bus and train collection still starts.
"""

from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

from lamp_storage import S3Settings
from pydantic import DirectoryPath, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .keys import GTFSRT_KEY_VARIABLE, ApiKeys, key_problem


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_ignore_empty=True, hide_input_in_errors=True
    )

    cta_bus_key: SecretStr
    cta_train_key: SecretStr
    cta_gtfsrt_key: SecretStr | None = None

    @model_validator(mode="after")
    def _keys_are_valid(self) -> Self:
        self.api_keys()
        return self

    def api_keys(self) -> ApiKeys:
        gtfsrt = None
        if self.cta_gtfsrt_key is not None and self.gtfsrt_key_problem() is None:
            gtfsrt = self.cta_gtfsrt_key.get_secret_value()
        return ApiKeys(
            bus=self.cta_bus_key.get_secret_value(),
            train=self.cta_train_key.get_secret_value(),
            gtfsrt=gtfsrt,
        )

    def gtfsrt_key_problem(self) -> str | None:
        """Say why a GTFS-Realtime key that is set was left out, or return None."""
        if self.cta_gtfsrt_key is None:
            return None
        problem = key_problem(GTFSRT_KEY_VARIABLE, self.cta_gtfsrt_key.get_secret_value())
        if problem is None:
            return None
        return f"{problem}, so the GTFS-Realtime feeds are skipped"


class CollectorSettings(Settings):
    """Settings for a running collector, which also needs its buffer folder."""

    lamp_buffer_dir: Path


class HealthSettings(CollectorSettings):
    """Settings for the health check, which reports to each ping URL that is set.

    The state files are the ones the GTFS fetch and the nightly stages write.
    Compaction, inference and publishing are each watched only once their
    state file is set.
    """

    lamp_gtfs_state_file: Path
    lamp_compact_state_file: Path | None = None
    lamp_infer_state_file: Path | None = None
    lamp_publish_state_file: Path | None = None
    lamp_health_ping_url: SecretStr | None = None
    lamp_gtfs_ping_url: SecretStr | None = None
    lamp_compact_ping_url: SecretStr | None = None
    lamp_infer_ping_url: SecretStr | None = None
    lamp_publish_ping_url: SecretStr | None = None

    @model_validator(mode="after")
    def _ping_urls_are_https(self) -> Self:
        urls = {
            "LAMP_HEALTH_PING_URL": self.lamp_health_ping_url,
            "LAMP_GTFS_PING_URL": self.lamp_gtfs_ping_url,
            "LAMP_COMPACT_PING_URL": self.lamp_compact_ping_url,
            "LAMP_INFER_PING_URL": self.lamp_infer_ping_url,
            "LAMP_PUBLISH_PING_URL": self.lamp_publish_ping_url,
        }
        for setting, url in urls.items():
            if url is not None and not _is_https(url.get_secret_value()):
                raise ValueError(f"{setting} must be an https URL (the value is not shown)")
        return self


def _is_https(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and bool(parts.netloc)


class UploaderSettings(S3Settings):
    """Settings for the uploader, which needs object storage keys but no CTA keys."""

    lamp_buffer_dir: DirectoryPath
