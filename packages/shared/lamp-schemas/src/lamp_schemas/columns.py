"""Typed columns, as every stage that writes or reads a table names them."""

from dataclasses import dataclass
from enum import StrEnum


class ColumnType(StrEnum):
    TEXT = "text"
    INTEGER = "integer"
    DOUBLE = "double"
    BOOLEAN = "boolean"
    DATE = "date"
    TIMESTAMP = "timestamp"
    JSON = "json"
    TEXT_LIST = "text_list"

    @property
    def duckdb_type(self) -> str:
        """The DuckDB type that holds the column's values, with timestamps aware of time zone."""
        return _DUCKDB_TYPES[self]


_DUCKDB_TYPES = {
    ColumnType.TEXT: "VARCHAR",
    ColumnType.INTEGER: "BIGINT",
    ColumnType.DOUBLE: "DOUBLE",
    ColumnType.BOOLEAN: "BOOLEAN",
    ColumnType.DATE: "DATE",
    ColumnType.TIMESTAMP: "TIMESTAMPTZ",
    ColumnType.JSON: "JSON",
    ColumnType.TEXT_LIST: "VARCHAR[]",
}


@dataclass(frozen=True)
class Column:
    name: str
    type: ColumnType
