"""How much memory compaction gives DuckDB, and how it reads JSON rows into typed columns."""

from collections.abc import Iterable
from pathlib import Path

from lamp_duck import quote
from lamp_schemas import Column, ColumnType

# Under this limit a date of bus pings, the largest file, takes about 0.5 GB in
# all, which leaves room for the collector on a small host.
DEFAULT_MEMORY_LIMIT_MB = 400

_DUCKDB_TYPES = {
    ColumnType.TEXT: "VARCHAR",
    ColumnType.INTEGER: "BIGINT",
    ColumnType.DOUBLE: "DOUBLE",
    ColumnType.BOOLEAN: "BOOLEAN",
    ColumnType.DATE: "DATE",
    ColumnType.TIMESTAMP: "TIMESTAMPTZ",
    ColumnType.JSON: "JSON",
}


def read_ndjson(path: Path, columns: Iterable[Column]) -> str:
    """A query reading newline-delimited JSON at path into the given columns and types."""
    types = ", ".join(
        f"{quote(column.name)}: {quote(_DUCKDB_TYPES[column.type])}" for column in columns
    )
    return f"read_json({quote(str(path))}, format = 'newline_delimited', columns = {{{types}}})"
