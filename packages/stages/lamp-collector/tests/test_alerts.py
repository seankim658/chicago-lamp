from pathlib import Path

import pytest
from lamp_collector.alerts import Found, heartbeats
from lamp_collector.heartbeat import Heartbeat
from lamp_collector.settings import HealthSettings

HOST_URL = "https://hc-ping.example/host"
GTFS_URL = "https://hc-ping.example/gtfs"
COMPACT_URL = "https://hc-ping.example/compact"
INFER_URL = "https://hc-ping.example/infer"
PUBLISH_URL = "https://hc-ping.example/publish"
FOUND = Found(
    host=["disk: low"],
    gtfs=["gtfs: old"],
    compact=["compact: old"],
    infer=["infer: old"],
    publish=["publish: old"],
)


@pytest.fixture(autouse=True)
def no_ping_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in (
        "LAMP_HEALTH_PING_URL",
        "LAMP_GTFS_PING_URL",
        "LAMP_COMPACT_PING_URL",
        "LAMP_INFER_PING_URL",
        "LAMP_PUBLISH_PING_URL",
    ):
        monkeypatch.delenv(variable, raising=False)


def settings(tmp_path: Path, **urls: str) -> HealthSettings:
    lines = [
        "CTA_BUS_KEY=Bus0Key0Bus0Key0Bus0Key0B",
        "CTA_TRAIN_KEY=train0key0train0key0train0key012",
        f"LAMP_BUFFER_DIR={tmp_path}",
        f"LAMP_GTFS_STATE_FILE={tmp_path / 'gtfs.json'}",
        *(f"{name.upper()}={url}" for name, url in urls.items()),
    ]
    env = tmp_path / ".env"
    env.write_text("\n".join(lines) + "\n")
    return HealthSettings(_env_file=env)


def test_each_stage_with_its_own_url_reports_only_its_own_problems(tmp_path: Path) -> None:
    urls = settings(
        tmp_path,
        lamp_health_ping_url=HOST_URL,
        lamp_gtfs_ping_url=GTFS_URL,
        lamp_compact_ping_url=COMPACT_URL,
        lamp_infer_ping_url=INFER_URL,
        lamp_publish_ping_url=PUBLISH_URL,
    )

    assert heartbeats(FOUND, urls) == [
        Heartbeat("LAMP_HEALTH_PING_URL", HOST_URL, ("disk: low",)),
        Heartbeat("LAMP_GTFS_PING_URL", GTFS_URL, ("gtfs: old",)),
        Heartbeat("LAMP_COMPACT_PING_URL", COMPACT_URL, ("compact: old",)),
        Heartbeat("LAMP_INFER_PING_URL", INFER_URL, ("infer: old",)),
        Heartbeat("LAMP_PUBLISH_PING_URL", PUBLISH_URL, ("publish: old",)),
    ]


def test_a_stage_without_its_own_url_reports_to_the_host(tmp_path: Path) -> None:
    urls = settings(tmp_path, lamp_health_ping_url=HOST_URL, lamp_compact_ping_url=COMPACT_URL)

    assert heartbeats(FOUND, urls) == [
        Heartbeat(
            "LAMP_HEALTH_PING_URL",
            HOST_URL,
            ("disk: low", "gtfs: old", "infer: old", "publish: old"),
        ),
        Heartbeat("LAMP_COMPACT_PING_URL", COMPACT_URL, ("compact: old",)),
    ]


def test_a_stage_not_watched_reports_nowhere(tmp_path: Path) -> None:
    urls = settings(tmp_path, lamp_health_ping_url=HOST_URL, lamp_compact_ping_url=COMPACT_URL)
    found = Found(host=[], gtfs=[], compact=None, infer=None, publish=None)

    assert heartbeats(found, urls) == [Heartbeat("LAMP_HEALTH_PING_URL", HOST_URL, ())]


def test_with_no_host_url_the_problems_routed_to_it_are_only_logged(tmp_path: Path) -> None:
    urls = settings(tmp_path, lamp_gtfs_ping_url=GTFS_URL)

    assert heartbeats(FOUND, urls) == [Heartbeat("LAMP_GTFS_PING_URL", GTFS_URL, ("gtfs: old",))]
