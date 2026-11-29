from pathlib import Path

import pytest
from lamp_collector.settings import UploaderSettings
from pydantic import ValidationError

STORAGE_KEY = "uploader-secret-access-key-0123456789"
VARIABLES = (
    "LAMP_BUFFER_DIR",
    "LAMP_S3_ENDPOINT_URL",
    "LAMP_PRIVATE_BUCKET",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_DEFAULT_REGION",
    "CTA_BUS_KEY",
    "CTA_TRAIN_KEY",
)


@pytest.fixture
def settings_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every uploader setting in the environment, run from a folder with no .env."""
    monkeypatch.chdir(tmp_path)
    for variable in VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    buffer = tmp_path / "buffer"
    buffer.mkdir()
    monkeypatch.setenv("LAMP_BUFFER_DIR", str(buffer))
    monkeypatch.setenv("LAMP_S3_ENDPOINT_URL", "https://0123abcd.r2.cloudflarestorage.com")
    monkeypatch.setenv("LAMP_PRIVATE_BUCKET", "chicago-lamp-private")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "uploader-access-key-id")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", STORAGE_KEY)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "auto")
    return buffer


def test_the_uploader_needs_no_cta_keys(settings_env: Path) -> None:
    settings = UploaderSettings()

    assert settings.lamp_buffer_dir == settings_env
    assert settings.lamp_private_bucket == "chicago-lamp-private"
    assert settings.credentials().secret_access_key == STORAGE_KEY


@pytest.mark.usefixtures("settings_env")
def test_the_uploader_checks_the_storage_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAMP_S3_ENDPOINT_URL", "http://0123abcd.r2.cloudflarestorage.com")

    with pytest.raises(ValidationError, match="LAMP_S3_ENDPOINT_URL must be an https URL"):
        UploaderSettings()


@pytest.mark.usefixtures("settings_env")
def test_a_buffer_folder_that_does_not_exist_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LAMP_BUFFER_DIR", str(tmp_path / "absent"))

    with pytest.raises(ValidationError, match="lamp_buffer_dir"):
        UploaderSettings()
