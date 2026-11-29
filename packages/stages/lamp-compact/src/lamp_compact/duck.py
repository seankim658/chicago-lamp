"""DuckDB, set up to stay small beside the collector and to write the same file for the same input.

One thread and a memory limit keep it from crowding the collector on a small
host, and work that doesn't fit in memory spills to a local folder.
"""

from collections.abc import Iterable
from pathlib import Path

import duckdb
from lamp_schemas import Column, ColumnType

MEMORY_LIMIT = "1GB"

_DUCKDB_TYPES = {
    ColumnType.TEXT: "VARCHAR",
    ColumnType.INTEGER: "BIGINT",
    ColumnType.BOOLEAN: "BOOLEAN",
    ColumnType.TIMESTAMP: "TIMESTAMPTZ",
    ColumnType.JSON: "JSON",
}


def connect(spill_dir: Path) -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect(":memory:")
    connection.execute(f"SET memory_limit = {quote(MEMORY_LIMIT)}")
    connection.execute("SET threads = 1")
    connection.execute(f"SET temp_directory = {quote(str(spill_dir))}")
    connection.execute("SET TimeZone = 'UTC'")
    return connection


def read_ndjson(path: Path, columns: Iterable[Column]) -> str:
    """A query reading newline-delimited JSON at path into the given columns and types."""
    types = ", ".join(
        f"{quote(column.name)}: {quote(_DUCKDB_TYPES[column.type])}" for column in columns
    )
    return f"read_json({quote(str(path))}, format = 'newline_delimited', columns = {{{types}}})"


def write_parquet(connection: duckdb.DuckDBPyConnection, query: str, path: Path) -> None:
    connection.execute(f"COPY ({query}) TO {quote(str(path))} (FORMAT parquet, COMPRESSION zstd)")


def quote(text: str) -> str:
    """Text as a SQL string literal."""
    return "'" + text.replace("'", "''") + "'"
