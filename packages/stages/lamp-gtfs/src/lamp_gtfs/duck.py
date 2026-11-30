"""DuckDB, set up to stay small beside the collector on a small host."""

from pathlib import Path

import duckdb

# A version's largest file, stop_times.txt, converts well within this. With the
# zip held in memory too, the fetch stays under its service's memory cap.
MEMORY_LIMIT_MB = 300


def connect(spill_dir: Path) -> duckdb.DuckDBPyConnection:
    """A one-thread DuckDB connection that spills to spill_dir past its memory limit."""
    connection = duckdb.connect(":memory:")
    connection.execute(f"SET memory_limit = {quote(f'{MEMORY_LIMIT_MB}MB')}")
    connection.execute("SET threads = 1")
    connection.execute(f"SET temp_directory = {quote(str(spill_dir))}")
    return connection


def quote(text: str) -> str:
    """Text as a SQL string literal."""
    return "'" + text.replace("'", "''") + "'"
