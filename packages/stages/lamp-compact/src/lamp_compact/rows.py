"""Read a good CTA response into one row per entry, such as a ping, holding every field CTA sent.

Each documented field keeps CTA's value under CTA's name, checked against its
column's type, and a field missing from an entry is null. Fields CTA adds later
are kept together in extra_fields, which is null when there are none. A value
of the wrong type stops the response, since it usually means CTA changed the
feed.
"""

import json
from collections.abc import Callable

from lamp_schemas import BUS_VEHICLE_TABLE, TRAIN_POSITION_TABLE, ColumnType, CompactedTable, Feed

Row = dict[str, object]

_SHOWN_VALUE_LENGTH = 80
# Train Tracker names each route entry's line in this field.
_LINE_FIELD = "@name"


class InvalidRowError(ValueError):
    """A response, or an entry in it, doesn't have the shape or types CTA documents."""


def read_rows(feed: Feed, body: bytes) -> list[Row]:
    """The rows of one response, without the poll time and raw path that place it."""
    reader = _READERS.get(feed)
    if reader is None:
        raise InvalidRowError(f"{feed.value} has no row reader")
    return reader(body)


def _bus_vehicles(body: bytes) -> list[Row]:
    response = _object(_json(body), "bustime-response")
    vehicles = _entries(response, "vehicle")
    return [
        _entry_row(BUS_VEHICLE_TABLE, vehicle, f"vehicle {number}")
        for number, vehicle in enumerate(vehicles)
    ]


def _train_positions(body: bytes) -> list[Row]:
    response = _object(_json(body), "ctatt")
    tmst = _optional_text(response.get("tmst"), "ctatt.tmst")
    rows: list[Row] = []
    for route in _entries(response, "route"):
        line = _optional_text(route.get(_LINE_FIELD), f"route.{_LINE_FIELD}")
        for train in _entries(route, "train"):
            label = f"train {len(rows)}"
            rows.append(
                {"line": line, "tmst": tmst, **_entry_row(TRAIN_POSITION_TABLE, train, label)}
            )
    return rows


def _entry_row(table: CompactedTable, entry: dict[str, object], label: str) -> Row:
    row: Row = {}
    for column in table.fields:
        value = entry.get(column.name)
        if not _fits(value, column.type):
            raise InvalidRowError(
                f"{label} field {column.name} must be {column.type.value} or null, "
                f"got {_show(value)}"
            )
        row[column.name] = value
    documented = {column.name for column in table.fields}
    extra = {name: value for name, value in entry.items() if name not in documented}
    row["extra_fields"] = extra or None
    return row


def _fits(value: object, kind: ColumnType) -> bool:
    if value is None:
        return True
    if kind is ColumnType.TEXT:
        return isinstance(value, str)
    if kind is ColumnType.INTEGER:
        return isinstance(value, int) and not isinstance(value, bool)
    if kind is ColumnType.BOOLEAN:
        return isinstance(value, bool)
    raise InvalidRowError(f"an entry field can't have column type {kind.value}")


def _json(body: bytes) -> object:
    try:
        document: object = json.loads(body)
    except ValueError:
        raise InvalidRowError(f"body is not JSON: {_show(body)}") from None
    return document


def _object(document: object, name: str) -> dict[str, object]:
    value = document.get(name) if isinstance(document, dict) else None
    if not isinstance(value, dict):
        raise InvalidRowError(f"{name} must be an object, got {_show(value)}")
    return value


def _entries(parent: dict[str, object], name: str) -> list[dict[str, object]]:
    """Read a list CTA sends as a list, a lone object when it has one entry, or nothing."""
    value = parent.get(name)
    if value is None:
        return []
    entries: list[dict[str, object]] = []
    for item in value if isinstance(value, list) else [value]:
        if not isinstance(item, dict):
            raise InvalidRowError(f"{name} entry must be an object, got {_show(item)}")
        entries.append(item)
    return entries


def _optional_text(value: object, label: str) -> str | None:
    if value is not None and not isinstance(value, str):
        raise InvalidRowError(f"{label} must be text or null, got {_show(value)}")
    return value


def _show(value: object) -> str:
    shown = repr(value)
    if len(shown) > _SHOWN_VALUE_LENGTH:
        return f"{shown[:_SHOWN_VALUE_LENGTH]}..."
    return shown


_READERS: dict[Feed, Callable[[bytes], list[Row]]] = {
    Feed.BUS_VEHICLES: _bus_vehicles,
    Feed.TRAIN_POSITIONS: _train_positions,
}
