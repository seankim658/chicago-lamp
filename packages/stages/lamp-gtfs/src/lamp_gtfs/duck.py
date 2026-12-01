"""How much memory the schedule archive gives DuckDB."""

from pathlib import Path

import duckdb
import lamp_duck

# A version's largest file, stop_times.txt, converts well within this. With the
# zip held in memory too, the fetch stays under its service's memory cap.
MEMORY_LIMIT_MB = 300


def connect(spill_dir: Path) -> duckdb.DuckDBPyConnection:
    return lamp_duck.connect(spill_dir, MEMORY_LIMIT_MB)
