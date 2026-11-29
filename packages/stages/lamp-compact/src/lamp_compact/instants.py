"""Which pings are repeats, told apart by vehicle and by the instant CTA stamped on them.

CTA stamps a ping with Chicago local time as text, and when daylight saving
time ends the same text names two instants an hour apart. Each time is read
with whichever of Chicago's offsets puts it nearest the poll that saw it,
since a ping is never far from its poll. The instant only tells repeats
apart, and compacted files keep CTA's text.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from lamp_schemas import CHICAGO

from .pings import InvalidPingError


@dataclass(frozen=True)
class PingIdentity:
    """The fields that, with the instant of the time field, say which ping a row is."""

    fields: tuple[str, ...]
    time_field: str
    time_format: str


BUS_IDENTITY = PingIdentity(("vid",), "tmstmp", "%Y%m%d %H:%M:%S")
TRAIN_IDENTITY = PingIdentity(("line", "rn"), "prdt", "%Y-%m-%dT%H:%M:%S")


def ping_instant(
    identity: PingIdentity, row: Mapping[str, object], poll_time: datetime
) -> datetime:
    """The instant of the row's time field in UTC, as near the poll as Chicago's offsets allow."""
    local = _local_time(identity, row.get(identity.time_field))
    candidates = [local.replace(tzinfo=CHICAGO, fold=fold).astimezone(UTC) for fold in (0, 1)]
    return min(candidates, key=lambda instant: abs(instant - poll_time))


def _local_time(identity: PingIdentity, value: object) -> datetime:
    if not isinstance(value, str):
        raise InvalidPingError(
            f"{identity.time_field} is needed to tell repeated pings apart, got {value!r}"
        )
    try:
        # Left without an offset here, since the caller picks which of Chicago's applies.
        return datetime.strptime(value, identity.time_format)
    except ValueError:
        raise InvalidPingError(
            f"{identity.time_field} must look like {identity.time_format}, got {value!r}"
        ) from None
