"""The GTFS version a service date uses, read from the schedule archive's service date map."""

from datetime import date
from pathlib import Path

import duckdb
from lamp_duck import quote
from lamp_schemas import SERVICE_DATE, SERVICE_DATES_KEY, STATIC_VERSION

from .inputs import InvalidInputError


def static_version(
    connection: duckdb.DuckDBPyConnection, service_dates: Path, day: date
) -> str | None:
    """The SHA-256 of the version the date uses, or None when no version has service on it."""
    # Column names are constants, the path is a quoted literal and the date a parameter.
    query = (
        f"SELECT {STATIC_VERSION.name} FROM read_parquet({quote(str(service_dates))}) "  # noqa: S608
        f"WHERE {SERVICE_DATE.name} = ?"
    )
    rows = connection.execute(query, [day]).fetchall()
    if len(rows) > 1:
        raise InvalidInputError(f"{SERVICE_DATES_KEY} lists {day} {len(rows)} times, not once")
    if not rows:
        return None
    version: str = rows[0][0]
    return version
