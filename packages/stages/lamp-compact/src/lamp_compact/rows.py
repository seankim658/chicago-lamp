"""Read a good CTA response into one row per entry, such as a ping, holding every field CTA sent.

GTFS-Realtime responses are protocol buffers, read by their own module.

Each documented field keeps CTA's value under CTA's name, checked against its
column's type, and a field missing from an entry is null. Fields CTA adds later
are kept together in extra_fields, which is null when there are none. A value
of the wrong type stops the response, since it usually means CTA changed the
feed.
"""

import json
from collections.abc import Callable, Iterable
from typing import NamedTuple

from lamp_schemas import (
    BUS_PATTERN_TABLE,
    BUS_ROUTE_TABLE,
    BUS_VEHICLE_TABLE,
    POINT_LIST,
    TRAIN_POSITION_TABLE,
    Column,
    ColumnType,
    CompactedTable,
    Feed,
)

from .errors import InvalidRowError
from .protobuf_rows import read_trip_updates, read_vehicle_positions

Row = dict[str, object]

_SHOWN_VALUE_LENGTH = 80
# Train Tracker names each route entry's line in this field.
_LINE_FIELD = "@name"
# Bus Tracker lists a pattern's own points in pt, and a detour's points in dtrpt.
_POINT_LISTS = ("pt", "dtrpt")
# The pattern's own fields, without the point list column compaction fills in.
_PATTERN_FIELDS = tuple(
    column for column in BUS_PATTERN_TABLE.response_columns if column != POINT_LIST
)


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
    row = _typed_fields(table.fields, entry, label)
    row["extra_fields"] = _extra_fields(entry, _names(table.fields)) or None
    return row


def _bus_patterns(body: bytes) -> list[Row]:
    response = _object(_json(body), "bustime-response")
    rows: list[Row] = []
    for number, pattern in enumerate(_entries(response, "ptr")):
        rows.extend(_pattern_rows(pattern, f"pattern {number}"))
    return rows


def _pattern_rows(pattern: dict[str, object], label: str) -> list[Row]:
    """One row per point of each point list, each carrying the pattern's fields.

    A pattern with no points still gets one row, so its fields aren't lost.
    """
    table = BUS_PATTERN_TABLE
    shared = _typed_fields(_PATTERN_FIELDS, pattern, label)
    shared_extra = _extra_fields(pattern, [*_names(_PATTERN_FIELDS), *_POINT_LISTS])
    rows: list[Row] = []
    for listed in _listed_points(pattern, label) or [_ListedPoint(None, {}, label)]:
        point_extra = _extra_fields(listed.point, _names(table.fields))
        clash = shared_extra.keys() & point_extra.keys()
        if clash:
            raise InvalidRowError(
                f"{listed.label} and its pattern both have the new field {min(clash)}"
            )
        fields = _typed_fields(table.fields, listed.point, listed.label)
        extra = {**shared_extra, **point_extra} or None
        rows.append({**shared, POINT_LIST.name: listed.list_name, **fields, "extra_fields": extra})
    return rows


class _ListedPoint(NamedTuple):
    list_name: str | None
    point: dict[str, object]
    label: str


def _listed_points(pattern: dict[str, object], label: str) -> list[_ListedPoint]:
    """Every point of the pattern, its own points first and then its detour's."""
    listed: list[_ListedPoint] = []
    for name in _POINT_LISTS:
        for number, point in enumerate(_entries(pattern, name)):
            listed.append(_ListedPoint(name, point, f"{label} {name} point {number}"))
    return listed


def _bus_routes(body: bytes) -> list[Row]:
    response = _object(_json(body), "bustime-response")
    routes = _entries(response, "routes")
    return [
        _entry_row(BUS_ROUTE_TABLE, route, f"route {number}") for number, route in enumerate(routes)
    ]


def _typed_fields(columns: tuple[Column, ...], entry: dict[str, object], label: str) -> Row:
    row: Row = {}
    for column in columns:
        value = entry.get(column.name)
        if not _fits(value, column.type):
            raise InvalidRowError(
                f"{label} field {column.name} must be {column.type.value} or null, "
                f"got {_show(value)}"
            )
        row[column.name] = value
    return row


def _extra_fields(entry: dict[str, object], documented: Iterable[str]) -> dict[str, object]:
    known = set(documented)
    return {name: value for name, value in entry.items() if name not in known}


def _names(columns: tuple[Column, ...]) -> list[str]:
    return [column.name for column in columns]


def _fits(value: object, kind: ColumnType) -> bool:
    if value is None:
        return True
    if kind is ColumnType.TEXT:
        return isinstance(value, str)
    if kind is ColumnType.INTEGER:
        return isinstance(value, int) and not isinstance(value, bool)
    if kind is ColumnType.DOUBLE:
        # A whole number is a decimal CTA wrote without its ".0".
        return isinstance(value, int | float) and not isinstance(value, bool)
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
    Feed.BUS_PATTERNS: _bus_patterns,
    Feed.BUS_ROUTES: _bus_routes,
    Feed.GTFSRT_VEHICLE_POSITIONS: read_vehicle_positions,
    Feed.GTFSRT_TRIP_UPDATES: read_trip_updates,
}
