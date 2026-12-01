from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

import duckdb
import pytest
from lamp_duck import identifier, quote
from lamp_schemas import (
    BUS_VEHICLE_TABLE,
    SERVICE_DATE_COLUMNS,
    SERVICE_DATES_KEY,
    Column,
    ColumnType,
    Feed,
    compacted_key,
)
from lamp_storage import LocalStore

_DUCKDB_TYPES = {
    ColumnType.TEXT: "VARCHAR",
    ColumnType.INTEGER: "BIGINT",
    ColumnType.DOUBLE: "DOUBLE",
    ColumnType.BOOLEAN: "BOOLEAN",
    ColumnType.DATE: "DATE",
    ColumnType.TIMESTAMP: "TIMESTAMPTZ",
    ColumnType.JSON: "JSON",
}

Ping = dict[str, object]


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "bucket")


@pytest.fixture
def work_dir(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    work.mkdir()
    return work


def parquet(folder: Path, columns: Sequence[Column], rows: Sequence[Sequence[object]]) -> bytes:
    """A Parquet file with the columns and rows, as a stage would write it."""
    path = folder / "staged.parquet"
    definition = ", ".join(
        f"{identifier(column.name)} {_DUCKDB_TYPES[column.type]}" for column in columns
    )
    with duckdb.connect() as connection:
        connection.execute("SET TimeZone = 'UTC'")
        connection.execute(f"CREATE TABLE staged ({definition})")
        if rows:
            marks = ", ".join("?" for _ in columns)
            # The marks are constants, and values are parameters.
            connection.executemany(f"INSERT INTO staged VALUES ({marks})", rows)  # noqa: S608
        connection.execute(f"COPY staged TO {quote(str(path))} (FORMAT parquet)")
    data = path.read_bytes()
    path.unlink()
    return data


@pytest.fixture
def put_pings(store: LocalStore, tmp_path: Path) -> Callable[..., None]:
    """Store a collection date's compacted bus file holding the pings, unset fields null.

    Columns named in drop are left out, as in a file compacted by older code.
    """

    def put(day: date, *pings: Ping, drop: Sequence[str] = ()) -> None:
        columns = [column for column in BUS_VEHICLE_TABLE.columns if column.name not in drop]
        rows = [[ping.get(column.name) for column in columns] for ping in pings]
        store.put(compacted_key(Feed.BUS_VEHICLES, day), parquet(tmp_path, columns, rows))

    return put


@pytest.fixture
def put_service_dates(
    store: LocalStore, tmp_path: Path
) -> Callable[[Sequence[tuple[date, str]]], None]:
    def put(mapped: Sequence[tuple[date, str]]) -> None:
        store.put(SERVICE_DATES_KEY, parquet(tmp_path, SERVICE_DATE_COLUMNS, mapped))

    return put
