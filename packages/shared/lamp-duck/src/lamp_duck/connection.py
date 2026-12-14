"""DuckDB, set up to stay small beside the collector and to give the same file for the same input.

One thread and a memory limit keep it from crowding the collector on a small
host, and work that doesn't fit in memory spills to a local folder. Times are
read and shown in UTC, so no result depends on the host's time zone.
"""

from pathlib import Path

import duckdb

from .sql import quote


def connect(spill_dir: Path, memory_limit_mb: int) -> duckdb.DuckDBPyConnection:
    """A DuckDB connection that works past its memory limit by spilling to spill_dir."""
    connection = duckdb.connect(":memory:")
    connection.execute(f"SET memory_limit = {quote(f'{memory_limit_mb}MB')}")
    connection.execute("SET threads = 1")
    connection.execute(f"SET temp_directory = {quote(str(spill_dir))}")
    connection.execute("SET TimeZone = 'UTC'")
    return connection


def write_parquet(
    connection: duckdb.DuckDBPyConnection,
    query: str,
    path: Path,
    row_group_rows: int | None = None,
) -> None:
    """Write a query's rows to a Parquet file, in row groups of row_group_rows when it is given.

    The writer holds a whole row group in memory, so wide rows need small groups to fit.
    """
    options = "FORMAT parquet, COMPRESSION zstd"
    if row_group_rows is not None:
        if row_group_rows < 1:
            raise ValueError(f"a row group must hold at least 1 row, got {row_group_rows}")
        options += f", ROW_GROUP_SIZE {row_group_rows}"
    connection.execute(f"COPY ({query}) TO {quote(str(path))} ({options})")


def parquet_rows(connection: duckdb.DuckDBPyConnection, path: Path) -> int:
    # The path is a quoted literal, so nothing is injected.
    query = f"SELECT count(*) FROM read_parquet({quote(str(path))})"  # noqa: S608
    result = connection.execute(query).fetchone()
    if result is None:
        raise duckdb.Error(f"DuckDB returned no row count for {path}")
    count: int = result[0]
    return count
