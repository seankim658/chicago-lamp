"""How each compacted feed tells a row seen again in a later poll from a new one.

A row is named by its key fields, and for a ping also by the instant CTA
stamped on it. CTA stamps a ping with Chicago local time as text, and when
daylight saving time ends the same text names two instants an hour apart. Each
time is read with whichever of Chicago's offsets puts it nearest the poll that
saw it, since a ping is never far from its poll. The instant only tells
repeats apart, and compacted files keep CTA's text.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum

from lamp_schemas import CHICAGO

from .rows import InvalidRowError


@dataclass(frozen=True)
class Stamp:
    """A field holding a Chicago local time as text, and the format CTA writes it in."""

    field: str
    format: str


class Keep(Enum):
    """Which rows sharing a key the file keeps."""

    # The first row, for a key that names one row.
    FIRST_ROW = "first row"
    # Every row of the first response with the key, for a key that names a
    # group of rows, so the rows of two responses are never mixed.
    FIRST_RESPONSE = "first response"


@dataclass(frozen=True)
class RepeatRule:
    fields: tuple[str, ...]
    keep: Keep = Keep.FIRST_ROW
    stamp: Stamp | None = None


BUS_VEHICLE_STAMP = Stamp("tmstmp", "%Y%m%d %H:%M:%S")
TRAIN_POSITION_STAMP = Stamp("prdt", "%Y-%m-%dT%H:%M:%S")
BUS_VEHICLE_REPEATS = RepeatRule(("vid",), stamp=BUS_VEHICLE_STAMP)
TRAIN_POSITION_REPEATS = RepeatRule(("line", "rn"), stamp=TRAIN_POSITION_STAMP)
BUS_PATTERN_REPEATS = RepeatRule(("pid",), Keep.FIRST_RESPONSE)
BUS_ROUTE_REPEATS = RepeatRule(("rt",))


def stamped_instant(stamp: Stamp, row: Mapping[str, object], poll_time: datetime) -> datetime:
    """The instant of the row's stamp in UTC, as near the poll as Chicago's offsets allow."""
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
