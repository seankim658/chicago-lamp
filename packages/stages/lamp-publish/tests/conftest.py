from collections.abc import Callable, Sequence
from pathlib import Path

import duckdb
import pytest
from lamp_duck import quote

ParquetMaker = Callable[[Sequence[str | None]], bytes]


@pytest.fixture
def parquet_file(tmp_path: Path) -> ParquetMaker:
    """Make the bytes of a Parquet file with one row for each pipeline version given."""
    folder = tmp_path / "made"
    folder.mkdir()
    made = 0

    def make(versions: Sequence[str | None]) -> bytes:
        nonlocal made
        made += 1
        path = folder / f"{made}.parquet"
        connection = duckdb.connect()
        connection.execute(f"COPY ({_rows_query(versions)}) TO {quote(str(path))} (FORMAT parquet)")
        connection.close()
        return path.read_bytes()

    return make


def _rows_query(versions: Sequence[str | None]) -> str:
    if not versions:
        return "SELECT NULL::BIGINT AS stop_sequence, NULL::VARCHAR AS pipeline_version LIMIT 0"
    rows = ", ".join(
        f"({index}, {'NULL' if version is None else quote(version)})"
        for index, version in enumerate(versions)
    )
    return f"SELECT * FROM (VALUES {rows}) AS t(stop_sequence, pipeline_version)"  # noqa: S608
