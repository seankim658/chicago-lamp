"""The map of service dates to the GTFS version each date uses, rebuilt whole from the archive.

A version has service on a date when one of its services runs then, by its
calendar's weekdays and date range, with its calendar dates adding or
removing single days. Of the versions with service on a date, the date uses
the one first seen most recently by that date, since CTA can post a zip before
it takes effect. A date before any of them was seen uses the earliest seen.
Ties go to the version seen until later, then to the higher hash, so the same
archive always gives the same map.
"""

import logging
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from lamp_schemas import SERVICE_DATE, SERVICE_DATES_KEY, STATIC_VERSION, gtfs_table_key
from lamp_storage import Store

from .archive import GtfsArchive, Sighting
from .duck import connect, quote
from .tables import TableWriter

logger = logging.getLogger(__name__)

# No real service runs this long, so a longer one is a typo that would fill memory with days.
MAX_SERVICE_DAYS = 1100
_WEEKDAYS = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")


class InvalidCalendarError(ValueError):
    """A version's calendar can't say which dates it has service on."""


class MissingTablesError(ValueError):
    """A version seen in the archive has no tables to read its calendar from."""


@dataclass(frozen=True)
class SeenRange:
    sha256: str
    first_seen: date
    last_seen: date


class ServiceDateMap:
    def __init__(self, store: Store) -> None:
        self._store = store

    def write(self) -> int:
        """Rebuild the map from every sighted version, and return how many dates it maps.

        Raise MissingTablesError when a sighted version lacks tables, and
        InvalidCalendarError when its calendar can't be read, leaving any
        earlier map in place.
        """
        ranges = seen_ranges(GtfsArchive(self._store).sightings())
        with TemporaryDirectory() as folder, closing(connect(Path(folder))) as connection:
            _load_seen(connection, ranges)
            for seen in ranges:
                self._load_calendar(connection, seen.sha256, Path(folder))
            output = Path(folder) / "service_dates.parquet"
            connection.execute(f"COPY ({_CHOICE}) TO {quote(str(output))} (FORMAT parquet)")
            self._store.put(SERVICE_DATES_KEY, output.read_bytes())
            mapped = _count(connection, output)
        logger.info("mapped %d service dates to %d GTFS versions", mapped, len(ranges))
        return mapped

    def _load_calendar(
        self, connection: duckdb.DuckDBPyConnection, sha256: str, folder: Path
    ) -> None:
        if not TableWriter(self._store).has_tables(sha256):
            raise MissingTablesError(
                f"GTFS version {sha256} has no tables, so the tables command must run first"
            )
        try:
            for table, insert in (("calendar", _INSERT_WEEKLY), ("calendar_dates", _INSERT_DAYS)):
                path = self._download(sha256, table, folder)
                if path is not None:
                    connection.execute(insert.format(source=quote(str(path))), [sha256])
            _check_spans(connection, sha256)
        except duckdb.Error as error:
            raise InvalidCalendarError(f"GTFS version {sha256}: {error}") from None

    def _download(self, sha256: str, table: str, folder: Path) -> Path | None:
        """The version's table in a local file, or None when its zip lacked that file."""
        key = gtfs_table_key(sha256, table)
        if not self._store.exists(key):
            return None
        path = folder / f"{sha256}-{table}.parquet"
        path.write_bytes(self._store.get(key))
        return path


def seen_ranges(sightings: Iterable[Sighting]) -> list[SeenRange]:
    """Each version's first and last sighting, in hash order."""
    dates: dict[str, list[date]] = {}
    for sighting in sightings:
        dates.setdefault(sighting.sha256, []).append(sighting.seen_on)
    return [SeenRange(sha256, min(days), max(days)) for sha256, days in sorted(dates.items())]


def _load_seen(connection: duckdb.DuckDBPyConnection, ranges: list[SeenRange]) -> None:
    connection.execute(
        "CREATE TABLE seen (sha256 VARCHAR, first_seen DATE, last_seen DATE);"
        "CREATE TABLE weekly (sha256 VARCHAR, service_id VARCHAR, weekdays VARCHAR[], "
        "start_date DATE, end_date DATE);"
        "CREATE TABLE days (sha256 VARCHAR, service_id VARCHAR, day DATE, exception_type VARCHAR)"
    )
    for seen in ranges:
        connection.execute(
            "INSERT INTO seen VALUES (?, ?, ?)", [seen.sha256, seen.first_seen, seen.last_seen]
        )


def _check_spans(connection: duckdb.DuckDBPyConnection, sha256: str) -> None:
    # The values are parameters, so nothing is injected.
    row = connection.execute(
        "SELECT service_id, start_date, end_date FROM weekly "
        "WHERE sha256 = ? AND (end_date - start_date >= ? OR end_date < start_date) LIMIT 1",
        [sha256, MAX_SERVICE_DAYS],
    ).fetchone()
    if row is not None:
        service_id, start, end = row
        raise InvalidCalendarError(
            f"GTFS version {sha256} service {service_id} must run forwards for under "
            f"{MAX_SERVICE_DAYS} days, got {start} to {end}"
        )


_WEEKDAY_LIST = ", ".join(f"coalesce({name}, '0')" for name in _WEEKDAYS)

# Every query below is built from constants, with values passed as parameters
# and paths as quoted literals, so nothing is injected.

# A weekday column holds 1 when the service runs on that weekday.
_INSERT_WEEKLY = (
    "INSERT INTO weekly SELECT ?, service_id, "  # noqa: S608
    f"[{_WEEKDAY_LIST}], "
    "strptime(start_date, '%Y%m%d')::DATE, strptime(end_date, '%Y%m%d')::DATE "
    "FROM read_parquet({source})"
)
# An exception type of 1 adds the date to the service, and 2 removes it.
_INSERT_DAYS = (
    "INSERT INTO days SELECT ?, service_id, strptime(date, '%Y%m%d')::DATE, exception_type "
    "FROM read_parquet({source})"
)

_CHOICE = f"""
WITH weekly_days AS (
    SELECT w.sha256, w.service_id, d::DATE AS day
    FROM weekly w, generate_series(w.start_date, w.end_date, INTERVAL 1 DAY) AS g(d)
    WHERE w.weekdays[dayofweek(d) + 1] = '1'
),
kept AS (
    SELECT sha256, service_id, day FROM weekly_days
    EXCEPT
    SELECT sha256, service_id, day FROM days WHERE exception_type = '2'
),
running AS (
    SELECT sha256, service_id, day FROM kept
    UNION
    SELECT sha256, service_id, day FROM days WHERE exception_type = '1'
),
candidates AS (
    SELECT DISTINCT r.sha256, r.day, s.first_seen, s.last_seen
    FROM running r JOIN seen s USING (sha256)
)
SELECT day AS {SERVICE_DATE.name}, sha256 AS {STATIC_VERSION.name}
FROM candidates
QUALIFY row_number() OVER (
    PARTITION BY day
    ORDER BY first_seen <= day DESC,
             CASE WHEN first_seen <= day THEN first_seen END DESC,
             CASE WHEN first_seen > day THEN first_seen END ASC,
             last_seen DESC,
             sha256 DESC
) = 1
ORDER BY day
"""  # noqa: S608


def _count(connection: duckdb.DuckDBPyConnection, path: Path) -> int:
    # The path is a quoted literal, so nothing is injected.
    row = connection.execute(f"SELECT count(*) FROM read_parquet({quote(str(path))})").fetchone()  # noqa: S608
    if row is None:
        raise duckdb.Error(f"DuckDB returned no row count for {path}")
    count: int = row[0]
    return count
