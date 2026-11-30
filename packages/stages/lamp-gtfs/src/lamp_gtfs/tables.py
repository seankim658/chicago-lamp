"""Each archived GTFS version as Parquet tables, one per GTFS file that later stages read.

Every column stays text, as the zip writes it, so a table holds what CTA sent
and no value is lost to a guessed type. An empty field reads as null. A file
the zip lacks gets no table. The trips table is written last, and every feed
has trips.txt, so a version whose trips table exists has all its tables.
"""

import csv
import io
import logging
import shutil
import zipfile
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from lamp_storage import Store

from .archive import zip_key

logger = logging.getLogger(__name__)

TABLES_PREFIX = "gtfs/tables/"
# Written in this order, with trips last.
TABLE_NAMES = ("shapes", "calendar", "calendar_dates", "routes", "stops", "stop_times", "trips")
_LAST_TABLE = TABLE_NAMES[-1]
# A version's largest file, stop_times.txt, converts well within this. With the
# zip held in memory too, the fetch stays under its service's memory cap.
MEMORY_LIMIT_MB = 300


class InvalidTableError(ValueError):
    """A GTFS file in a stored zip can't be read as CSV."""


def table_key(sha256: str, table: str) -> str:
    return f"{TABLES_PREFIX}{sha256}/{table}.parquet"


class TableWriter:
    def __init__(self, store: Store) -> None:
        self._store = store

    def has_tables(self, sha256: str) -> bool:
        return self._store.exists(table_key(sha256, _LAST_TABLE))

    def ensure(self, sha256: str, data: bytes | None = None) -> bool:
        """Write the version's tables unless they exist, and return whether it wrote them.

        Reads the zip from the archive when data isn't given. Raise
        InvalidTableError when a file can't be read, leaving the trips table
        unwritten so the next run tries again.
        """
        if self.has_tables(sha256):
            return False
        zip_data = self._store.get(zip_key(sha256)) if data is None else data
        written = self._write_all(sha256, zip_data)
        logger.info("wrote GTFS version %s as tables: %s", sha256, ", ".join(written))
        return True

    def _write_all(self, sha256: str, data: bytes) -> list[str]:
        written: list[str] = []
        with (
            TemporaryDirectory() as folder,
            zipfile.ZipFile(io.BytesIO(data)) as archive,
            closing(_connect(Path(folder))) as connection,
        ):
            names = set(archive.namelist())
            for table in TABLE_NAMES:
                if f"{table}.txt" not in names:
                    continue
                parquet = _convert(archive, table, Path(folder), connection)
                self._store.put(table_key(sha256, table), parquet.read_bytes())
                parquet.unlink()
                written.append(table)
        return written


def _convert(
    archive: zipfile.ZipFile, table: str, folder: Path, connection: duckdb.DuckDBPyConnection
) -> Path:
    """Copy one file out of the zip and write it as Parquet, returning the Parquet file."""
    text_file = folder / f"{table}.txt"
    parquet = folder / f"{table}.parquet"
    # Opened by name, so a path inside the zip can never reach outside the folder.
    with archive.open(f"{table}.txt") as source, text_file.open("wb") as target:
        shutil.copyfileobj(source, target)
    columns = ", ".join(f"{_quote(name)}: 'VARCHAR'" for name in _header(text_file, table))
    # Nothing is guessed, since DuckDB's guess takes a longer row for the header.
    reader = (
        f"read_csv({_quote(str(text_file))}, auto_detect = false, header = true, "
        f"columns = {{{columns}}}, delim = ',', quote = '\"', escape = '\"', strict_mode = true)"
    )
    # Every name and path is a quoted literal, so nothing is injected.
    output = f"{_quote(str(parquet))} (FORMAT parquet, COMPRESSION zstd)"
    copy = f"COPY (SELECT * FROM {reader}) TO {output}"  # noqa: S608
    try:
        connection.execute(copy)
    except duckdb.Error as error:
        raise InvalidTableError(f"{table}.txt can't be read as GTFS CSV: {error}") from None
    finally:
        text_file.unlink()
    return parquet


def _header(csv_file: Path, table: str) -> list[str]:
    """The column names on the file's first line, without any byte order mark."""
    try:
        with csv_file.open(newline="", encoding="utf-8-sig") as text:
            header = next(csv.reader(text), None)
    except UnicodeDecodeError:
        raise InvalidTableError(f"{table}.txt is not UTF-8 text") from None
    if not header:
        raise InvalidTableError(f"{table}.txt has no header line")
    return header


def _connect(spill_dir: Path) -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect(":memory:")
    connection.execute(f"SET memory_limit = {_quote(f'{MEMORY_LIMIT_MB}MB')}")
    connection.execute("SET threads = 1")
    connection.execute(f"SET temp_directory = {_quote(str(spill_dir))}")
    return connection


def _quote(text: str) -> str:
    """Text as a SQL string literal."""
    return "'" + text.replace("'", "''") + "'"
