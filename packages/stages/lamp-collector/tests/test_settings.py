from pathlib import Path

import pytest
from lamp_collector.keys import KeyKind
from lamp_collector.settings import CollectorSettings, HealthSettings, Settings
from pydantic import ValidationError

BUS_KEY = "Bus0Key0Bus0Key0Bus0Key0B"
TRAIN_KEY = "train0key0train0key0train0key012"
OTHER_KEY = "other0key0other0key0other0key0"
GTFSRT_KEY = "gtfsrt0key0gtfsrt0key0gtfsrt0k"


@pytest.fixture(autouse=True)
def no_cta_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CTA_BUS_KEY", raising=False)
    monkeypatch.delenv("CTA_TRAIN_KEY", raising=False)
    monkeypatch.delenv("CTA_GTFSRT_KEY", raising=False)
    monkeypatch.delenv("LAMP_BUFFER_DIR", raising=False)
    monkeypatch.delenv("LAMP_HEALTH_PING_URL", raising=False)
    monkeypatch.delenv("LAMP_GTFS_PING_URL", raising=False)
    monkeypatch.delenv("LAMP_COMPACT_PING_URL", raising=False)
    monkeypatch.delenv("LAMP_COMPACT_STATE_FILE", raising=False)
    monkeypatch.delenv("LAMP_INFER_PING_URL", raising=False)
    monkeypatch.delenv("LAMP_INFER_STATE_FILE", raising=False)
    monkeypatch.delenv("LAMP_PUBLISH_PING_URL", raising=False)
    monkeypatch.delenv("LAMP_PUBLISH_STATE_FILE", raising=False)
    monkeypatch.delenv("LAMP_GTFS_STATE_FILE", raising=False)


def env_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / ".env"
    path.write_text(text)
    return path


def test_keys_are_read_from_the_env_file(tmp_path: Path) -> None:
    path = env_file(
        tmp_path, f"CTA_BUS_KEY={BUS_KEY}\nCTA_TRAIN_KEY={TRAIN_KEY}\nAWS_DEFAULT_REGION=auto\n"
    )

    keys = Settings(_env_file=path).api_keys()

    assert keys.for_kind(KeyKind.BUS) == BUS_KEY
    assert keys.for_kind(KeyKind.TRAIN) == TRAIN_KEY


def test_environment_variables_win_over_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = env_file(tmp_path, f"CTA_BUS_KEY={OTHER_KEY}\nCTA_TRAIN_KEY={TRAIN_KEY}\n")
    monkeypatch.setenv("CTA_BUS_KEY", BUS_KEY)

    assert Settings(_env_file=path).api_keys().bus == BUS_KEY


def test_a_missing_env_file_is_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CTA_BUS_KEY", BUS_KEY)
    monkeypatch.setenv("CTA_TRAIN_KEY", TRAIN_KEY)

    assert Settings(_env_file=tmp_path / "absent.env").api_keys().train == TRAIN_KEY


def test_a_missing_key_is_named_without_showing_the_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CTA_BUS_KEY", BUS_KEY)

    with pytest.raises(ValidationError, match="cta_train_key") as caught:
        Settings(_env_file=None)

    assert BUS_KEY not in str(caught.value)


def test_a_malformed_key_is_refused_without_showing_either_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CTA_BUS_KEY", BUS_KEY)
    monkeypatch.setenv("CTA_TRAIN_KEY", f"{TRAIN_KEY} ")

    with pytest.raises(ValidationError, match="CTA_TRAIN_KEY must be") as caught:
        Settings(_env_file=None)

    assert BUS_KEY not in str(caught.value)
    assert TRAIN_KEY not in str(caught.value)


def test_repr_never_shows_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CTA_BUS_KEY", BUS_KEY)
    monkeypatch.setenv("CTA_TRAIN_KEY", TRAIN_KEY)

    text = repr(Settings(_env_file=None))

    assert BUS_KEY not in text
    assert TRAIN_KEY not in text


def test_gtfs_realtime_key_is_read_when_set(tmp_path: Path) -> None:
    path = env_file(
        tmp_path, f"CTA_BUS_KEY={BUS_KEY}\nCTA_TRAIN_KEY={TRAIN_KEY}\nCTA_GTFSRT_KEY={GTFSRT_KEY}\n"
    )

    assert Settings(_env_file=path).api_keys().gtfsrt == GTFSRT_KEY


def test_an_empty_gtfs_realtime_key_counts_as_unset(tmp_path: Path) -> None:
    path = env_file(
        tmp_path, f"CTA_BUS_KEY={BUS_KEY}\nCTA_TRAIN_KEY={TRAIN_KEY}\nCTA_GTFSRT_KEY=\n"
    )

    assert not Settings(_env_file=path).api_keys().has(KeyKind.GTFSRT)


def test_a_malformed_gtfs_realtime_key_is_left_out_so_collection_still_starts(
    tmp_path: Path,
) -> None:
    path = env_file(
        tmp_path, f"CTA_BUS_KEY={BUS_KEY}\nCTA_TRAIN_KEY={TRAIN_KEY}\nCTA_GTFSRT_KEY=abc-def\n"
    )

    settings = Settings(_env_file=path)

    assert not settings.api_keys().has(KeyKind.GTFSRT)
    assert settings.api_keys().bus == BUS_KEY
    assert settings.gtfsrt_key_problem() == (
        "CTA_GTFSRT_KEY must be 16 or more letters and digits only, got 7 characters "
        "(the value is not shown), so the GTFS-Realtime feeds are skipped"
    )


def test_a_well_formed_or_unset_gtfs_realtime_key_has_no_problem(tmp_path: Path) -> None:
    unset = env_file(tmp_path, f"CTA_BUS_KEY={BUS_KEY}\nCTA_TRAIN_KEY={TRAIN_KEY}\n")
    well_formed = tmp_path / "with-gtfsrt.env"
    well_formed.write_text(
        f"CTA_BUS_KEY={BUS_KEY}\nCTA_TRAIN_KEY={TRAIN_KEY}\nCTA_GTFSRT_KEY={GTFSRT_KEY}\n"
    )

    assert Settings(_env_file=unset).gtfsrt_key_problem() is None
    assert Settings(_env_file=well_formed).gtfsrt_key_problem() is None


def test_the_collector_reads_its_buffer_folder(tmp_path: Path) -> None:
    path = env_file(
        tmp_path,
        f"CTA_BUS_KEY={BUS_KEY}\nCTA_TRAIN_KEY={TRAIN_KEY}\nLAMP_BUFFER_DIR=/var/lib/lamp\n",
    )

    assert CollectorSettings(_env_file=path).lamp_buffer_dir == Path("/var/lib/lamp")


def test_the_collector_refuses_to_start_without_a_buffer_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CTA_BUS_KEY", BUS_KEY)
    monkeypatch.setenv("CTA_TRAIN_KEY", TRAIN_KEY)

    with pytest.raises(ValidationError, match="lamp_buffer_dir"):
        CollectorSettings(_env_file=None)


PING_URL = "https://hc-ping.example/4f1c0de0-secret-check-id"


GTFS_STATE_FILE = "/var/lib/lamp/gtfs/fetch-state.json"


def health_env(tmp_path: Path, ping_line: str, gtfs_line: str | None = None) -> Path:
    if gtfs_line is None:
        gtfs_line = f"LAMP_GTFS_STATE_FILE={GTFS_STATE_FILE}"
    return env_file(
        tmp_path,
        f"CTA_BUS_KEY={BUS_KEY}\nCTA_TRAIN_KEY={TRAIN_KEY}\nLAMP_BUFFER_DIR=/var/lib/lamp\n"
        f"{gtfs_line}\n{ping_line}\n",
    )


def test_the_health_check_reads_the_gtfs_state_file(tmp_path: Path) -> None:
    settings = HealthSettings(_env_file=health_env(tmp_path, "LAMP_HEALTH_PING_URL="))

    assert settings.lamp_gtfs_state_file == Path(GTFS_STATE_FILE)


def test_the_health_check_needs_the_gtfs_state_file(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="lamp_gtfs_state_file"):
        HealthSettings(_env_file=health_env(tmp_path, "LAMP_HEALTH_PING_URL=", gtfs_line=""))


def test_the_health_check_reads_its_ping_url(tmp_path: Path) -> None:
    settings = HealthSettings(_env_file=health_env(tmp_path, f"LAMP_HEALTH_PING_URL={PING_URL}"))

    assert settings.lamp_health_ping_url is not None
    assert settings.lamp_health_ping_url.get_secret_value() == PING_URL
    assert PING_URL not in repr(settings)


def test_an_empty_ping_url_counts_as_unset(tmp_path: Path) -> None:
    settings = HealthSettings(_env_file=health_env(tmp_path, "LAMP_HEALTH_PING_URL="))

    assert settings.lamp_health_ping_url is None


@pytest.mark.parametrize(
    "setting",
    [
        "LAMP_HEALTH_PING_URL",
        "LAMP_GTFS_PING_URL",
        "LAMP_COMPACT_PING_URL",
        "LAMP_INFER_PING_URL",
        "LAMP_PUBLISH_PING_URL",
    ],
)
def test_a_ping_url_that_is_not_https_is_refused_without_showing_it(
    tmp_path: Path, setting: str
) -> None:
    plain = PING_URL.replace("https", "http")

    with pytest.raises(ValidationError, match=f"{setting} must be") as caught:
        HealthSettings(_env_file=health_env(tmp_path, f"{setting}={plain}"))

    assert "secret-check-id" not in str(caught.value)


def test_compaction_is_not_watched_until_its_state_file_is_set(tmp_path: Path) -> None:
    settings = HealthSettings(_env_file=health_env(tmp_path, "LAMP_HEALTH_PING_URL="))

    assert settings.lamp_compact_state_file is None


def test_inference_is_not_watched_until_its_state_file_is_set(tmp_path: Path) -> None:
    settings = HealthSettings(_env_file=health_env(tmp_path, "LAMP_HEALTH_PING_URL="))

    assert settings.lamp_infer_state_file is None


def test_publishing_is_not_watched_until_its_state_file_is_set(tmp_path: Path) -> None:
    settings = HealthSettings(_env_file=health_env(tmp_path, "LAMP_HEALTH_PING_URL="))

    assert settings.lamp_publish_state_file is None
