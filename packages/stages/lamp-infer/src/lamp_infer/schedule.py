"""The GTFS version a service date uses, read from the schedule archive's service date map."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
from lamp_duck import quote
from lamp_schemas import SERVICE_DATE, SERVICE_DATES_KEY, SERVICE_IDS, STATIC_VERSION

from .inputs import InvalidInputError

# Where Bus Tracker's service date begins and ends, in hours after midnight.
# The schedule's own dates begin at midnight.
BUS_DAY_START_HOUR = 3


@dataclass(frozen=True)
class ScheduledDay:
    """A service date's GTFS version and the services of it that run on the date."""

    static_version: str
    service_ids: tuple[str, ...]


def static_version(
    connection: duckdb.DuckDBPyConnection, service_dates: Path, day: date
) -> str | None:
    """The SHA-256 of the version the date uses, or None when no version has service on it."""
    rows = _map_rows(connection, service_dates, day, STATIC_VERSION.name)
    if not rows:
        return None
    return str(rows[0][0])


def scheduled_day(
    connection: duckdb.DuckDBPyConnection, service_dates: Path, day: date
) -> ScheduledDay | None:
    """The date's version and running services, or None when no version has service on it.

    Raise InvalidInputError when the map was written before it listed services.
    """
    # The path is a quoted literal, so nothing is injected.
    query = f"DESCRIBE SELECT * FROM read_parquet({quote(str(service_dates))})"  # noqa: S608
    described = connection.execute(query)
    if SERVICE_IDS.name not in {row[0] for row in described.fetchall()}:
        raise InvalidInputError(
            f"{SERVICE_DATES_KEY} lacks {SERVICE_IDS.name}, so the GTFS fetch must rebuild it"
        )
    rows = _map_rows(connection, service_dates, day, f"{STATIC_VERSION.name}, {SERVICE_IDS.name}")
    if not rows:
        return None
    version, service_ids = rows[0]
    if not isinstance(service_ids, list):
        raise InvalidInputError(f"{SERVICE_DATES_KEY} gives {day} no list of {SERVICE_IDS.name}")
    return ScheduledDay(str(version), tuple(str(service_id) for service_id in service_ids))


def _map_rows(
    connection: duckdb.DuckDBPyConnection, service_dates: Path, day: date, columns: str
) -> list[tuple[object, ...]]:
    """The map's rows for the date, which must number at most one."""
    # Column names are constants, the path is a quoted literal and the date a parameter.
    query = (
        f"SELECT {columns} FROM read_parquet({quote(str(service_dates))}) "  # noqa: S608
        f"WHERE {SERVICE_DATE.name} = ?"
    )
    rows = connection.execute(query, [day]).fetchall()
    if len(rows) > 1:
        raise InvalidInputError(f"{SERVICE_DATES_KEY} lists {day} {len(rows)} times, not once")
    return rows
