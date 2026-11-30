"""Where the schedule archive keeps each GTFS version's tables and which version each date uses.

Stages that read the schedule find a service date's version in the service
date map, then read that version's tables.
"""

from .columns import Column, ColumnType

GTFS_TABLES_PREFIX = "gtfs/tables/"
SERVICE_DATES_KEY = "gtfs/service_dates.parquet"

SERVICE_DATE = Column("service_date", ColumnType.DATE)
# The SHA-256 of the version's zip.
STATIC_VERSION = Column("static_version", ColumnType.TEXT)
SERVICE_DATE_COLUMNS = (SERVICE_DATE, STATIC_VERSION)


def gtfs_table_key(sha256: str, table: str) -> str:
    """The Parquet table of one GTFS file, such as trips, in the version with this SHA-256."""
    return f"{GTFS_TABLES_PREFIX}{sha256}/{table}.parquet"
