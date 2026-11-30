"""DuckDB, set up to stay small beside the collector and to write the same file for the same input.

One thread and a memory limit keep it from crowding the collector on a small
host, and work that doesn't fit in memory spills to a local folder.
"""

from collections.abc import Iterable
from pathlib import Path

import duckdb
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


def connect(spill_dir: Path, memory_limit_mb: int) -> duckdb.DuckDBPyConnection:
    """A DuckDB connection that works past its memory limit by spilling to spill_dir."""
    connection = duckdb.connect(":memory:")
    connection.execute(f"SET memory_limit = {quote(f'{memory_limit_mb}MB')}")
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


def parquet_rows(connection: duckdb.DuckDBPyConnection, path: Path) -> int:
    # The path is a quoted literal, so nothing is injected.
    query = f"SELECT count(*) FROM read_parquet({quote(str(path))})"  # noqa: S608
    result = connection.execute(query).fetchone()
    if result is None:
        raise duckdb.Error(f"DuckDB returned no row count for {path}")
    count: int = result[0]
    return count


def identifier(name: str) -> str:
    """A name as a quoted SQL identifier, so a column CTA names like a keyword still works."""
    return '"' + name.replace('"', '""') + '"'


def quote(text: str) -> str:
    """Text as a SQL string literal."""
    return "'" + text.replace("'", "''") + "'"
