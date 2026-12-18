"""What the manifest says about a published Parquet file, read from the file itself."""

import tempfile
from dataclasses import dataclass
from pathlib import Path

import duckdb
from lamp_duck import connect, quote

# A file's rows are counted from its footer and only one column is read, so
# this leaves the collector room.
MEMORY_LIMIT_MB = 100


class UnreadableFileError(Exception):
    """A file isn't Parquet that publishing can describe."""


@dataclass(frozen=True)
class FileStats:
    rows: int
    pipeline_version: str | None


def file_stats(data: bytes) -> FileStats:
    """Count the file's rows and read the one pipeline version its rows share.

    The version is None for a file with no rows. Raises UnreadableFileError
    when the data isn't Parquet or its rows name more than one version, since
    every row of a file comes from one inference run.
    """
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "file.parquet"
        path.write_bytes(data)
        connection = connect(Path(folder), MEMORY_LIMIT_MB)
        try:
            rows, versions, version = _read(connection, path)
        except duckdb.Error as error:
            raise UnreadableFileError(
                f"it can't be read as Parquet with a pipeline_version column: {error}"
            ) from error
        finally:
            connection.close()
    if versions > 1:
        raise UnreadableFileError(f"its rows name {versions} pipeline versions, not one")
    return FileStats(rows, version)


def _read(connection: duckdb.DuckDBPyConnection, path: Path) -> tuple[int, int, str | None]:
    # The path is a quoted literal, so nothing is injected.
    query = f"""
        SELECT count(*), count(DISTINCT pipeline_version), min(pipeline_version)
        FROM read_parquet({quote(str(path))})
    """  # noqa: S608
    result = connection.execute(query).fetchone()
    if result is None:
        raise duckdb.Error("DuckDB returned no row")
    rows, versions, version = result
    return rows, versions, version
