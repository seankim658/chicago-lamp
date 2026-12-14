"""Read a GTFS-Realtime response into one row per entity that holds a vehicle position.

Each single-valued field of the vehicle position, at any depth, fills the
column named by its path, with dots written as underscores, and a field that
isn't set is null. An enum keeps its value's name. Every other field of the
entity, such as a repeated field or another kind of entity beside the vehicle,
goes in extra_fields as the protocol buffer JSON mapping writes it, with each
field under its proto name. Fields the bindings don't know can't be named, so
an entity holding any keeps its whole encoding in extra_fields, in base64.
"""

import base64
from collections.abc import Iterable, Mapping
from typing import Protocol

from google.protobuf.json_format import MessageToDict
from google.protobuf.message import DecodeError, Message
from google.protobuf.unknown_fields import UnknownFieldSet
from google.transit import gtfs_realtime_pb2
from lamp_schemas import GTFSRT_VEHICLE_POSITION_TABLE, Column

from .errors import InvalidRowError

Row = dict[str, object]

# The key in extra_fields of an entity's encoding, kept when it holds fields
# the bindings don't know.
UNKNOWN_FIELDS_KEY = "unknown_fields_base64"
_HEADER_TIMESTAMP = "header_timestamp"
_ENTITY_ID = "id"
_VEHICLE = "vehicle"


class _EnumValue(Protocol):
    @property
    def name(self) -> str: ...


class _EnumType(Protocol):
    """What an enum's descriptor offers, under either protobuf implementation."""

    @property
    def values_by_number(self) -> Mapping[int, _EnumValue]: ...


def read_vehicle_positions(body: bytes) -> list[Row]:
    """The rows of one vehicle positions response, one per entity holding a vehicle."""
    message = _feed_message(body)
    header_timestamp = _set_value(message.header, "timestamp")
    return [
        _vehicle_row(entity, header_timestamp)
        for entity in message.entity
        if entity.HasField(_VEHICLE)
    ]


def field_paths(message_type: type[Message]) -> list[str]:
    """The column name of every single-valued field a message holds, at any depth, in order."""
    sample = message_type()
    paths: list[str] = []
    for field in sample.DESCRIPTOR.fields:
        if field.is_repeated:
            continue
        if field.message_type is None:
            paths.append(field.name)
            continue
        child = type(getattr(sample, field.name))
        paths.extend(f"{field.name}_{path}" for path in field_paths(child))
    return paths


def _feed_message(body: bytes) -> gtfs_realtime_pb2.FeedMessage:
    try:
        message = gtfs_realtime_pb2.FeedMessage.FromString(body)
    except DecodeError as error:
        raise InvalidRowError(f"body is not a GTFS-Realtime message: {error}") from None
    # The bindings read a body without its required header, such as an empty one.
    if not message.HasField("header"):
        raise InvalidRowError("GTFS-Realtime message has no header")
    return message


def _vehicle_row(entity: gtfs_realtime_pb2.FeedEntity, header_timestamp: object) -> Row:
    values: Row = {}
    extra: Row = {}
    _flatten(entity.vehicle, "", values, extra)
    row: Row = {_HEADER_TIMESTAMP: header_timestamp, _ENTITY_ID: entity.id}
    for column in _vehicle_columns():
        row[column.name] = values.pop(column.name, None)
    # A field a later version of the bindings adds has no column yet.
    extra.update({name: value for name, value in values.items() if value is not None})
    extra.update(_other_entity_fields(entity))
    if _has_unknown_fields(entity):
        extra[UNKNOWN_FIELDS_KEY] = base64.b64encode(entity.SerializeToString()).decode()
    row["extra_fields"] = extra or None
    return row


def _vehicle_columns() -> Iterable[Column]:
    """The table's columns that hold fields of the vehicle position."""
    fields = GTFSRT_VEHICLE_POSITION_TABLE.fields
    return [column for column in fields if column.name != _ENTITY_ID]


def _flatten(message: Message, prefix: str, values: Row, extra: Row) -> None:
    """Put each single-valued field set in message into values, and each repeated one into extra."""
    for field in message.DESCRIPTOR.fields:
        name = f"{prefix}{field.name}"
        if field.is_repeated:
            items = getattr(message, field.name)
            if items:
                extra[name] = [_json_value(field.enum_type, item) for item in items]
        elif field.message_type is not None:
            if message.HasField(field.name):
                _flatten(getattr(message, field.name), f"{name}_", values, extra)
        else:
            values[name] = _set_value(message, field.name)


def _set_value(message: Message, name: str) -> object:
    """A field's value, an enum's as its name, or None when the field isn't set."""
    if not message.HasField(name):
        return None
    value: object = getattr(message, name)
    enum_type = message.DESCRIPTOR.fields_by_name[name].enum_type
    if enum_type is not None and isinstance(value, int):
        return _enum_name(enum_type, value)
    return value


def _json_value(enum_type: _EnumType | None, value: object) -> object:
    if isinstance(value, Message):
        return MessageToDict(value, preserving_proto_field_name=True)
    if enum_type is not None and isinstance(value, int):
        return _enum_name(enum_type, value)
    return value


def _enum_name(enum_type: _EnumType, value: int) -> str:
    """The name of an enum's value, or the number as text for a value the bindings don't know."""
    known = enum_type.values_by_number.get(value)
    return known.name if known is not None else str(value)


def _other_entity_fields(entity: gtfs_realtime_pb2.FeedEntity) -> Row:
    """The entity's fields other than its id and vehicle, such as another kind of entity."""
    others = gtfs_realtime_pb2.FeedEntity()
    others.CopyFrom(entity)
    others.ClearField(_VEHICLE)
    others.ClearField(_ENTITY_ID)
    found: Row = MessageToDict(others, preserving_proto_field_name=True)
    return found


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
