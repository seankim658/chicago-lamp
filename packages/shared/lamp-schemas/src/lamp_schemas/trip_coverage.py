"""The trip coverage files inference writes, one per mode and service date.

Each row counts, for one route, direction and block of hours, the trips the
schedule starts, how many of them were seen and how many CTA cancelled, and
the trips seen that the schedule doesn't run on the date. A block's hours count
from midnight on the service date, as GTFS counts them, so a block can run past
midnight into the next day.
"""

from datetime import date

from .columns import Column, ColumnType
from .events import Mode

TRIP_COVERAGE_PREFIX = "trip_coverage/"

TRIP_COVERAGE_COLUMNS = (
    Column("service_date", ColumnType.DATE),
    # The GTFS route.
    Column("route_id", ColumnType.TEXT),
    # The GTFS direction, 0 or 1.
    Column("direction_id", ColumnType.INTEGER),
    # The hour after midnight on the service date at which the block starts.
    Column("block_start_hour", ColumnType.INTEGER),
    Column("scheduled_trips", ColumnType.INTEGER),
    # The scheduled trips a journey with a time at enough stops was matched to.
    Column("seen_trips", ColumnType.INTEGER),
    # The scheduled trips a trip update marked cancelled that weren't seen.
    Column("cancelled_trips", ColumnType.INTEGER),
    # The trips seen that the schedule doesn't run on the date.
    Column("unscheduled_trips", ColumnType.INTEGER),
    # The SHA-256 of the GTFS zip mapped to the service date.
    Column("static_version", ColumnType.TEXT),
    # The version of the code that wrote the row.
    Column("pipeline_version", ColumnType.TEXT),
)


def trip_coverage_key(mode: Mode, service_date: date) -> str:
    """The private trip coverage file of one mode and service date."""
    return f"{TRIP_COVERAGE_PREFIX}{mode.value}/{service_date.isoformat()}.parquet"
