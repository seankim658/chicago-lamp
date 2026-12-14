"""Read a GTFS-Realtime response into one row per entity, with a column per documented field.

A documented field is a single-valued field within the part of an entity a
table reads, such as its vehicle position, and fills the column named by its
path, with dots written as underscores. A field that isn't set is null, and an
enum keeps its value's name. The rest of the entity, such as its repeated
fields or another kind of entity beside the part, goes in extra_fields as the
protocol buffer JSON mapping writes it, with each field under its proto name
and the documented fields left out. Fields the bindings don't know can't be
named, so an entity holding any keeps its whole encoding there too, in base64.
"""

import base64
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from google.protobuf.json_format import MessageToDict
from google.protobuf.message import DecodeError, Message
from google.protobuf.unknown_fields import UnknownFieldSet
from google.transit import gtfs_realtime_pb2
from lamp_schemas import GTFSRT_TRIP_UPDATE_TABLE, GTFSRT_VEHICLE_POSITION_TABLE, CompactedTable

from .errors import InvalidRowError

Row = dict[str, object]
FieldPath = tuple[str, ...]

# The key in extra_fields of an entity's encoding, kept when it holds fields
# the bindings don't know.
UNKNOWN_FIELDS_KEY = "unknown_fields_base64"
_HEADER_TIMESTAMP = "header_timestamp"
_ENTITY_ID = "id"
_EXTRA_FIELDS = "extra_fields"


class _EnumValue(Protocol):
    @property
    def name(self) -> str: ...


class _EnumType(Protocol):
    """What an enum's descriptor offers, under either protobuf implementation."""

    @property
    def values_by_number(self) -> Mapping[int, _EnumValue]: ...


@dataclass(frozen=True)
class _EntityPart:
    """The field of an entity a table reads, and which of its fields the table documents."""

    field: str
    message_type: type[Message]
    # The part's own fields whose single-valued fields get columns, or all when None.
    documented: tuple[str, ...] | None = None


_VEHICLE_POSITION = _EntityPart("vehicle", gtfs_realtime_pb2.VehiclePosition)
_TRIP_UPDATE = _EntityPart(
    "trip_update",
    gtfs_realtime_pb2.TripUpdate,
    documented=("trip", "vehicle", "timestamp", "delay"),
)


def read_vehicle_positions(body: bytes) -> list[Row]:
    """One row per entity of the response that holds a vehicle position."""
    message = _feed_message(body)
    return [
        _VEHICLE_POSITION_READER.row(entity, message)
        for entity in message.entity
        if entity.HasField(_VEHICLE_POSITION.field)
    ]


def read_trip_updates(body: bytes) -> list[Row]:
    """One row per entity of the response, whatever kind it is."""
    message = _feed_message(body)
    return [_TRIP_UPDATE_READER.row(entity, message) for entity in message.entity]


def field_paths(message_type: type[Message], documented: Sequence[str] | None = None) -> list[str]:
    """The column name of every single-valued field a message holds, at any depth, in order.

    Only the fields named in documented, and the fields within them, are listed when it is given.
    """
    return ["_".join(path) for path in _paths(message_type, documented)]


def _paths(message_type: type[Message], documented: Sequence[str] | None = None) -> list[FieldPath]:
    sample = message_type()
    paths: list[FieldPath] = []
    for field in sample.DESCRIPTOR.fields:
        if field.is_repeated or (documented is not None and field.name not in documented):
            continue
        if field.message_type is None:
            paths.append((field.name,))
            continue
        child = type(getattr(sample, field.name))
        paths.extend((field.name, *path) for path in _paths(child))
    return paths


class _TableReader:
    """Turns entities into rows of one table, reading one part of each entity."""

    def __init__(self, table: CompactedTable, part: _EntityPart) -> None:
        self._part = part
        self._paths = {"_".join(path): path for path in _paths(part.message_type, part.documented)}
        columns = [column.name for column in table.fields if column.name != _ENTITY_ID]
        if columns != list(self._paths):
            raise ValueError(
                f"{table.feed.value} must have a column for each documented field, in order, "
                f"got {columns} for the fields {list(self._paths)}"
            )

    def row(
        self, entity: gtfs_realtime_pb2.FeedEntity, message: gtfs_realtime_pb2.FeedMessage
    ) -> Row:
        part = getattr(entity, self._part.field) if entity.HasField(self._part.field) else None
        row: Row = {
            _HEADER_TIMESTAMP: _value(message.header, ("timestamp",)),
            _ENTITY_ID: entity.id,
        }
        for name, path in self._paths.items():
            row[name] = None if part is None else _value(part, path)
        row[_EXTRA_FIELDS] = self._extra_fields(entity) or None
        return row

    def _extra_fields(self, entity: gtfs_realtime_pb2.FeedEntity) -> Row:
        rest = gtfs_realtime_pb2.FeedEntity()
        rest.CopyFrom(entity)
        rest.ClearField(_ENTITY_ID)
        for path in self._paths.values():
            _clear(rest, (self._part.field, *path))
        extra: Row = MessageToDict(rest, preserving_proto_field_name=True)
        if _has_unknown_fields(entity):
            extra[UNKNOWN_FIELDS_KEY] = base64.b64encode(entity.SerializeToString()).decode()
        return extra


_VEHICLE_POSITION_READER = _TableReader(GTFSRT_VEHICLE_POSITION_TABLE, _VEHICLE_POSITION)
_TRIP_UPDATE_READER = _TableReader(GTFSRT_TRIP_UPDATE_TABLE, _TRIP_UPDATE)


def _feed_message(body: bytes) -> gtfs_realtime_pb2.FeedMessage:
    try:
        message = gtfs_realtime_pb2.FeedMessage.FromString(body)
    except DecodeError as error:
        raise InvalidRowError(f"body is not a GTFS-Realtime message: {error}") from None
    # The bindings read a body without its required header, such as an empty one.
    if not message.HasField("header"):
        raise InvalidRowError("GTFS-Realtime message has no header")
    return message


def _value(message: Message, path: FieldPath) -> object:
    """The value at a field's path, an enum's as its name, or None when it isn't set."""
    for name in path[:-1]:
        if not message.HasField(name):
            return None
        message = getattr(message, name)
    name = path[-1]
    if not message.HasField(name):
        return None
    value: object = getattr(message, name)
    enum_type = message.DESCRIPTOR.fields_by_name[name].enum_type
    if enum_type is not None and isinstance(value, int):
        return _enum_name(enum_type, value)
    return value


def _enum_name(enum_type: _EnumType, value: int) -> str:
    """The name of an enum's value, or the number as text for a value the bindings don't know."""
    known = enum_type.values_by_number.get(value)
    return known.name if known is not None else str(value)


def _clear(message: Message, path: FieldPath) -> None:
    """Clear the field at path, and each message on the way that it leaves empty."""
    name = path[0]
    if len(path) == 1:
        message.ClearField(name)
        return
    if not message.HasField(name):
        return
    child = getattr(message, name)
    _clear(child, path[1:])
    if not child.ListFields():
        message.ClearField(name)


def _has_unknown_fields(message: Message) -> bool:
    if len(UnknownFieldSet(message)) > 0:
        return True
    for field, value in message.ListFields():
        if field.message_type is None:
            continue
        children = value if field.is_repeated else [value]
        if any(_has_unknown_fields(child) for child in children):
            return True
    return False
