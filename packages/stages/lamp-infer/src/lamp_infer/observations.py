"""Observers' platform timings, read from a CSV in the shared observation format.

A row repeated with the same values is a file merged in twice, so it is kept
once and counted. A clock offset can only be measured before the tap it
corrects. One observation ID with different values is refused, since
nothing says which row is right.
"""

import csv
import re
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from lamp_schemas import OBSERVATION_FORMAT, Column, ColumnType, ObservationFormatError

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_WHOLE_NUMBER = re.compile(r"-?[0-9]+")

# The format this reader understands. A change to the shared format must come
# with a change here, or reading refuses to start.
_VERSION = 1
_COLUMNS = (
    Column("format_version", ColumnType.INTEGER),
    Column("observation_id", ColumnType.TEXT),
    Column("stop_id", ColumnType.TEXT),
    Column("route_id", ColumnType.TEXT),
    Column("observed_utc_ms", ColumnType.INTEGER),
    Column("clock_offset_ms", ColumnType.INTEGER),
    Column("clock_checked_utc_ms", ColumnType.INTEGER),
)
_OPTIONAL = frozenset({"route_id"})
_NAMES = [column.name for column in _COLUMNS]


class InvalidObservationsError(ValueError):
    """An observation file breaks a rule of the observation format."""


@dataclass(frozen=True)
class Observation:
    observation_id: str
    stop_id: str
    route_id: str | None
    # The UTC instant the train stopped, after the clock correction.
    observed_at: datetime
    clock_offset_ms: int
    # When the offset was last measured, by the corrected clock.
    clock_checked_at: datetime


@dataclass(frozen=True)
class Observations:
    observations: tuple[Observation, ...]
    # Rows left out because an earlier row had the same values.
    repeated: int


def read_observations(path: Path) -> Observations:
    """Read every observation in a file, refusing the file at its first broken row."""
    _check_format()
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file)
        header = next(reader, None)
        if header != _NAMES:
            raise InvalidObservationsError(f"the header must be {_NAMES}, not {header}")
        rows = ((reader.line_num, row) for row in reader if row)
        return _without_repeats(_observation(line, row) for line, row in rows)


def _check_format() -> None:
    shared = (OBSERVATION_FORMAT.version, OBSERVATION_FORMAT.columns, OBSERVATION_FORMAT.optional)
    if shared != (_VERSION, _COLUMNS, _OPTIONAL):
        raise ObservationFormatError(
            f"the reader understands version {_VERSION} of the observation format, "
            f"but the format is version {OBSERVATION_FORMAT.version} with other columns"
        )


def _without_repeats(observations: Iterable[Observation]) -> Observations:
    kept: dict[str, Observation] = {}
    repeated = 0
    for observation in observations:
        earlier = kept.setdefault(observation.observation_id, observation)
        if earlier is observation:
            continue
        if earlier != observation:
            raise InvalidObservationsError(
                f"observation {observation.observation_id} appears twice with different values"
            )
        repeated += 1
    return Observations(tuple(kept.values()), repeated)


def _observation(line: int, row: Sequence[str]) -> Observation:
    if len(row) != len(_NAMES):
        raise InvalidObservationsError(
            f"line {line} has {len(row)} values, but the format has {len(_NAMES)} columns"
        )
    values = dict(zip(_NAMES, row, strict=True))
    version = _whole_number(line, values, "format_version")
    if version != _VERSION:
        raise InvalidObservationsError(
            f"line {line}: format_version must be {_VERSION}, not {version}"
        )
    observed_at, clock_checked_at = _times(line, values)
    return Observation(
        observation_id=_uuid(line, values),
        stop_id=_required(line, values, "stop_id"),
        route_id=values["route_id"] or None,
        observed_at=observed_at,
        clock_offset_ms=_whole_number(line, values, "clock_offset_ms"),
        clock_checked_at=clock_checked_at,
    )


def _times(line: int, values: dict[str, str]) -> tuple[datetime, datetime]:
    observed_ms = _whole_number(line, values, "observed_utc_ms")
    checked_ms = _whole_number(line, values, "clock_checked_utc_ms")
    if checked_ms > observed_ms:
        raise InvalidObservationsError(
            f"line {line}: clock_checked_utc_ms {checked_ms} is after observed_utc_ms {observed_ms}"
        )
    return _instant(observed_ms), _instant(checked_ms)


def _instant(milliseconds: int) -> datetime:
    return _EPOCH + timedelta(milliseconds=milliseconds)


def _required(line: int, values: dict[str, str], name: str) -> str:
    text = values[name]
    if not text:
        raise InvalidObservationsError(f"line {line}: {name} is required but empty")
    return text


def _whole_number(line: int, values: dict[str, str], name: str) -> int:
    text = _required(line, values, name)
    if not _WHOLE_NUMBER.fullmatch(text):
        raise InvalidObservationsError(f"line {line}: {name} must be a whole number, not {text!r}")
    return int(text)


def _uuid(line: int, values: dict[str, str]) -> str:
    text = _required(line, values, "observation_id")
    try:
        canonical = str(uuid.UUID(text))
    except ValueError:
        canonical = None
    # One spelling per ID, so a repeated row is always found.
    if text != canonical:
        raise InvalidObservationsError(
            f"line {line}: observation_id must be a lower-case hyphenated UUID, not {text!r}"
        )
    return text
