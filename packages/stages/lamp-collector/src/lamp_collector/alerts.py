"""Which Healthchecks.io check each problem the health check finds is reported to.

The host's own problems, such as a gap in polling, go to the host's check. Each
batch stage's problems go to the stage's own check when its URL is set, so one
stage failing for days can't hide a new problem elsewhere, since a check that
is already down sends no new alert. Without its own URL, a stage's problems go
to the host's check. A stage that isn't watched reports nowhere.
"""

from dataclasses import dataclass

from .heartbeat import Heartbeat
from .settings import HealthSettings


@dataclass(frozen=True)
class Found:
    """The problems found, by where they come from. A stage not watched has None."""

    host: list[str]
    gtfs: list[str]
    compact: list[str] | None
    infer: list[str] | None
    publish: list[str] | None

    def all(self) -> list[str]:
        return [
            *self.host,
            *self.gtfs,
            *(self.compact or []),
            *(self.infer or []),
            *(self.publish or []),
        ]


def heartbeats(found: Found, settings: HealthSettings) -> list[Heartbeat]:
    """One heartbeat for each check with a URL set, holding the problems routed to it."""
    host = list(found.host)
    own: list[Heartbeat] = []
    stages = (
        ("LAMP_GTFS_PING_URL", settings.lamp_gtfs_ping_url, found.gtfs),
        ("LAMP_COMPACT_PING_URL", settings.lamp_compact_ping_url, found.compact),
        ("LAMP_INFER_PING_URL", settings.lamp_infer_ping_url, found.infer),
        ("LAMP_PUBLISH_PING_URL", settings.lamp_publish_ping_url, found.publish),
    )
    for setting, url, problems in stages:
        if problems is None:
            continue
        if url is None:
            host.extend(problems)
        else:
            own.append(Heartbeat(setting, url.get_secret_value(), tuple(problems)))
    host_url = settings.lamp_health_ping_url
    if host_url is None:
        return own
    return [Heartbeat("LAMP_HEALTH_PING_URL", host_url.get_secret_value(), tuple(host)), *own]
