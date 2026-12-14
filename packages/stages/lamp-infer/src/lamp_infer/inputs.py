"""The files a service date is inferred from, downloaded into its work folder.

A service date's pings come from its own collection date and the next one, so a
trip past midnight is whole. Rail also reads the collection date before, so a
trip already under way at midnight is seen to have started earlier. Every file
must exist and have every compacted column, since a date missing one would
give trips that look complete when they are not. Bus also reads the GTFS-Realtime
vehicle positions of the same collection dates, which name each bus's trip. A
collection date before the first with a vehicle positions file was collected
without them, so it has none to read.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
from lamp_duck import quote
from lamp_schemas import (
    BUS_VEHICLE_TABLE,
    COMPACTED_PREFIX,
    GTFSRT_VEHICLE_POSITION_TABLE,
    SERVICE_DATES_KEY,
    TRAIN_POSITION_TABLE,
    CompactedTable,
    compacted_key,
    gtfs_table_key,
)
from lamp_storage import Store


class MissingInputError(ValueError):
    """A file inference needs is not in storage."""


class InvalidInputError(ValueError):
    """A file inference needs is in storage but holds something it can't read."""


@dataclass(frozen=True)
class CompactedFile:
    """A collection date's compacted file of one feed, downloaded."""

    collection_date: date
    path: Path


@dataclass(frozen=True)
class BusInputs:
    """A service date's bus ping files, its own collection date first, and the date map.

    The vehicle position files are those of the same collection dates that
    were collected with them, in date order, and may be none.
    """

    day: date
    ping_files: tuple[CompactedFile, CompactedFile]
    service_dates: Path
    position_files: tuple[CompactedFile, ...]


@dataclass(frozen=True)
class RailInputs:
    """A service date's train ping files, in date order from the day before, and the date map.

    The vehicle position files are those of the service date's own collection
    date and the next that were collected with them, in date order, and may be
    none. A trip of the date starts on it, so the day before has none of its
    positions.
    """

    day: date
    ping_files: tuple[CompactedFile, CompactedFile, CompactedFile]
    service_dates: Path
    position_files: tuple[CompactedFile, ...]


class InputFiles:
    """Downloads into one work folder, each checked before it is read."""

    def __init__(self, store: Store, connection: duckdb.DuckDBPyConnection, folder: Path) -> None:
        self._store = store
        self._connection = connection
        self._folder = folder

    def bus(self, day: date) -> BusInputs:
        following = day + timedelta(days=1)
        pings = (
            self.compacted(BUS_VEHICLE_TABLE, day),
            self.compacted(BUS_VEHICLE_TABLE, following),
        )
        positions = self._collected_since_first(GTFSRT_VEHICLE_POSITION_TABLE, (day, following))
        return BusInputs(day, pings, self.download(SERVICE_DATES_KEY), positions)

    def rail(self, day: date) -> RailInputs:
        pings = (
            self.compacted(TRAIN_POSITION_TABLE, day - timedelta(days=1)),
            self.compacted(TRAIN_POSITION_TABLE, day),
            self.compacted(TRAIN_POSITION_TABLE, day + timedelta(days=1)),
        )
        following = (day, day + timedelta(days=1))
        positions = self._collected_since_first(GTFSRT_VEHICLE_POSITION_TABLE, following)
        return RailInputs(day, pings, self.download(SERVICE_DATES_KEY), positions)

    def compacted(self, table: CompactedTable, collection_date: date) -> CompactedFile:
        """The date's compacted file of the table's feed, which must have every column."""
        key = compacted_key(table.feed, collection_date)
        path = self.download(key)
        missing = _missing_columns(
            self._connection, path, [column.name for column in table.columns]
        )
        if missing:
            raise InvalidInputError(
                f"{key} lacks the columns {', '.join(missing)}, so it must be compacted again"
            )
        return CompactedFile(collection_date, path)

    def gtfs_table(self, version: str, table: str, columns: Sequence[str]) -> Path:
        """One table of the GTFS version, such as trips, which must have the columns."""
        key = gtfs_table_key(version, table)
        path = self.download(key)
        missing = _missing_columns(self._connection, path, columns)
        if missing:
            raise InvalidInputError(
                f"{key} lacks the columns {', '.join(missing)}, so its GTFS IDs can't be read"
            )
        return path

    def _collected_since_first(
        self, table: CompactedTable, dates: Sequence[date]
    ) -> tuple[CompactedFile, ...]:
        """The table's file of each date from the first date any file of it exists."""
        collected = self.compacted_dates(table)
        if not collected:
            return ()
        return tuple(self.compacted(table, day) for day in dates if day >= collected[0])

    def compacted_dates(self, table: CompactedTable) -> list[date]:
        """Every collection date with a compacted file of the table's feed, oldest first."""
        prefix = f"{COMPACTED_PREFIX}{table.feed.value}/"
        return sorted(_key_date(prefix, key) for key in self._store.list_keys(prefix))

    def download(self, key: str) -> Path:
        if not self._store.exists(key):
            raise MissingInputError(f"{key} is not in storage")
        path = self._folder / key.replace("/", "-")
        path.write_bytes(self._store.get(key))
        return path


def create_ping_view(
    connection: duckdb.DuckDBPyConnection, view: str, files: Sequence[CompactedFile]
) -> None:
    """A view of the ping files, each row with the collection date of the file it came from."""
    # Dates and paths are quoted literals and the view name a constant, so nothing is injected.
    selects = [
        f"SELECT *, DATE {quote(file.collection_date.isoformat())} AS collection_date "  # noqa: S608
        f"FROM read_parquet({quote(str(file.path))})"
        for file in files
    ]
    connection.execute(f"CREATE VIEW {view} AS {' UNION ALL '.join(selects)}")


def _missing_columns(
    connection: duckdb.DuckDBPyConnection, path: Path, columns: Sequence[str]
) -> list[str]:
    # The path is a quoted literal, so nothing is injected.
    described = connection.execute(f"DESCRIBE SELECT * FROM read_parquet({quote(str(path))})")  # noqa: S608
    present = {row[0] for row in described.fetchall()}
    return [column for column in columns if column not in present]


def _key_date(prefix: str, key: str) -> date:
    name = key.removeprefix(prefix)
    try:
        if not name.endswith(_PARQUET):
            raise ValueError
        return date.fromisoformat(name.removesuffix(_PARQUET))
    except ValueError:
        raise InvalidInputError(
            f"{key} is not a compacted file, which is named {prefix}YYYY-MM-DD{_PARQUET}"
        ) from None


_PARQUET = ".parquet"
