"""How each compacted feed tells a row seen again in a later poll from a new one.

A row is named by its key fields, and for a ping also by the instant CTA
stamped on it. Bus Tracker and Train Tracker stamp a ping with Chicago local
time as text, and when daylight saving time ends the same text names two
instants an hour apart. Each time is read with whichever of Chicago's offsets
puts it nearest the poll that saw it, since a ping is never far from its poll.
GTFS-Realtime stamps a vehicle position in seconds since the Unix epoch, which
names one instant. Compacted files keep CTA's value and the instant beside it.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum

from lamp_schemas import CHICAGO

from .errors import InvalidRowError


@dataclass(frozen=True)
class Stamp:
    """A field holding a Chicago local time as text, and the format CTA writes it in."""

    field: str
    format: str


@dataclass(frozen=True)
class PosixStamp:
    """A field holding a whole number of seconds since the Unix epoch.

    An optional stamp gives no instant for a row without one, where a needed
    stamp stops the response.
    """

    field: str
    optional: bool = False


class Keep(Enum):
    """Which rows sharing a key the file keeps."""

    # The first row, for a key that names one row.
    FIRST_ROW = "first row"
    # Every row of the first response with the key, for a key that names a
    # group of rows, so the rows of two responses are never mixed.
    FIRST_RESPONSE = "first response"
    # Every row of every response, for a feed whose each response is new.
    EVERY_ROW = "every row"


@dataclass(frozen=True)
class RepeatRule:
    fields: tuple[str, ...]
    keep: Keep = Keep.FIRST_ROW
    stamp: Stamp | PosixStamp | None = None


BUS_VEHICLE_STAMP = Stamp("tmstmp", "%Y%m%d %H:%M:%S")
TRAIN_POSITION_STAMP = Stamp("prdt", "%Y-%m-%dT%H:%M:%S")
BUS_VEHICLE_REPEATS = RepeatRule(("vid",), stamp=BUS_VEHICLE_STAMP)
TRAIN_POSITION_REPEATS = RepeatRule(("line", "rn"), stamp=TRAIN_POSITION_STAMP)
BUS_PATTERN_REPEATS = RepeatRule(("pid",), Keep.FIRST_RESPONSE)
BUS_ROUTE_REPEATS = RepeatRule(("rt",))
# CTA can list one vehicle under several trips at the same instant.
GTFSRT_VEHICLE_POSITION_REPEATS = RepeatRule(
    ("vehicle_id", "trip_trip_id"), stamp=PosixStamp("timestamp")
)
# Only trip updates carry a time stamp, not the other entities beside them.
GTFSRT_TRIP_UPDATE_REPEATS = RepeatRule(
    (), Keep.EVERY_ROW, stamp=PosixStamp("timestamp", optional=True)
)


def stamped_instant(
    stamp: Stamp | PosixStamp, row: Mapping[str, object], poll_time: datetime
) -> datetime | None:
    """The instant of the row's stamp in UTC, as near the poll as Chicago's offsets allow.

    It is None only for a row without an optional stamp.
    """
    if isinstance(stamp, PosixStamp):
        return _posix_instant(stamp, row.get(stamp.field))
    local = _local_time(stamp, row.get(stamp.field))
    candidates = [local.replace(tzinfo=CHICAGO, fold=fold).astimezone(UTC) for fold in (0, 1)]
    return min(candidates, key=lambda instant: abs(instant - poll_time))


def _local_time(stamp: Stamp, value: object) -> datetime:
    if not isinstance(value, str):
        raise InvalidRowError(
            f"{stamp.field} is needed to tell repeated pings apart, got {value!r}"
        )
    try:
        # Left without an offset here, since the caller picks which of Chicago's applies.
        return datetime.strptime(value, stamp.format)
    except ValueError:
        raise InvalidRowError(
            f"{stamp.field} must look like {stamp.format}, got {value!r}"
        ) from None


def _posix_instant(stamp: PosixStamp, value: object) -> datetime | None:
    if value is None and stamp.optional:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise InvalidRowError(
            f"{stamp.field} is needed to tell repeated pings apart, got {value!r}"
        )
    return datetime.fromtimestamp(value, UTC)
