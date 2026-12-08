"""The CSV format of train arrivals recorded by observers on station platforms.

The format is defined once, in observations.json beside this module, so the
website's recording page and the comparison command read the same columns.
"""

import json
from dataclasses import dataclass
from importlib.resources import files

from .columns import Column, ColumnType

_FORMAT_FILE = "observations.json"
_COLUMN_KEYS = {"name", "type", "required", "meaning"}
_COLUMN_TYPES = {ColumnType.TEXT, ColumnType.INTEGER}


class ObservationFormatError(Exception):
    """The observation format breaks one of its own rules."""


@dataclass(frozen=True)
class ObservationFormat:
    version: int
    columns: tuple[Column, ...]
    # The columns whose value may be empty.
    optional: frozenset[str]


def parse_observation_format(text: str) -> ObservationFormat:
    """Read the format from its JSON text, checking the rules the readers rely on."""
    loaded = json.loads(text)
    if not isinstance(loaded, dict):
        raise ObservationFormatError(f"the format must be a JSON object, not {loaded!r}")
    version = loaded.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ObservationFormatError(f"version must be a whole number from 1, not {version!r}")
    entries = loaded.get("columns")
    if not isinstance(entries, list) or not entries:
        raise ObservationFormatError(f"columns must be a non-empty list, not {entries!r}")
    parsed = [_column(entry) for entry in entries]
    names = [column.name for column, _ in parsed]
    if len(set(names)) != len(names):
        raise ObservationFormatError(f"column names must be unique, not {names}")
    optional = frozenset(column.name for column, required in parsed if not required)
    return ObservationFormat(version, tuple(column for column, _ in parsed), optional)


def _column(entry: object) -> tuple[Column, bool]:
    if not isinstance(entry, dict) or set(entry) != _COLUMN_KEYS:
        raise ObservationFormatError(
            f"a column must have exactly {sorted(_COLUMN_KEYS)}: {entry!r}"
        )
    name, type_name, required = entry["name"], entry["type"], entry["required"]
    if not isinstance(name, str) or not name:
        raise ObservationFormatError(f"a column's name must be non-empty text, not {name!r}")
    if type_name not in _COLUMN_TYPES:
        raise ObservationFormatError(f"column {name} must be text or integer, not {type_name!r}")
    if not isinstance(required, bool):
        raise ObservationFormatError(
            f"column {name}'s required must be true or false, not {required!r}"
        )
    if not isinstance(entry["meaning"], str) or not entry["meaning"]:
        raise ObservationFormatError(f"column {name} must have a meaning")
    return Column(name, ColumnType(type_name)), required


OBSERVATION_FORMAT = parse_observation_format(
    files(__package__).joinpath(_FORMAT_FILE).read_text(encoding="utf-8")
)
