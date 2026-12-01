"""The files a service date is inferred from, downloaded into its work folder.

A service date's pings come from its own collection date and the next one, so a
trip past midnight is whole. Both files must exist and have every compacted
column, since a date missing either would give trips that look complete when
they are not.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
from lamp_duck import quote
from lamp_schemas import BUS_VEHICLE_TABLE, SERVICE_DATES_KEY, Feed, compacted_key
from lamp_storage import Store


class MissingInputError(ValueError):
    """A file inference needs is not in storage."""


class InvalidInputError(ValueError):
    """A file inference needs is in storage but lacks columns it reads."""


@dataclass(frozen=True)
class BusInputs:
    """A service date's bus ping files, its own collection date first, and the date map."""

    day: date
    ping_files: tuple[Path, Path]
    service_dates: Path


class InputLoader:
    def __init__(self, store: Store, connection: duckdb.DuckDBPyConnection) -> None:
        self._store = store
        self._connection = connection

    def bus(self, day: date, folder: Path) -> BusInputs:
        """Download the service date's bus inputs into folder, checking each ping file's columns."""
        following = day + timedelta(days=1)
        ping_files = (self._pings(day, folder), self._pings(following, folder))
        service_dates = self._download(SERVICE_DATES_KEY, folder / "service_dates.parquet")
        return BusInputs(day, ping_files, service_dates)

    def _pings(self, collection_date: date, folder: Path) -> Path:
        key = compacted_key(Feed.BUS_VEHICLES, collection_date)
        path = self._download(key, folder / f"bus_vehicles-{collection_date.isoformat()}.parquet")
        _check_columns(self._connection, key, path)
        return path

    def _download(self, key: str, path: Path) -> Path:
        if not self._store.exists(key):
            raise MissingInputError(f"{key} is not in storage")
        path.write_bytes(self._store.get(key))
        return path


def _check_columns(connection: duckdb.DuckDBPyConnection, key: str, path: Path) -> None:
    # The path is a quoted literal, so nothing is injected.
    described = connection.execute(f"DESCRIBE SELECT * FROM read_parquet({quote(str(path))})")  # noqa: S608
    present = {row[0] for row in described.fetchall()}
    missing = [column.name for column in BUS_VEHICLE_TABLE.columns if column.name not in present]
    if missing:
        raise InvalidInputError(
            f"{key} lacks the columns {', '.join(missing)}, so it must be compacted again"
        )
