"""The private rail arrival window files inference writes, one per service date.

A rail arrival's time is the midpoint of the prdt of its run's last ping
before the change of next station and of its first ping after. The event
file keeps only the midpoint, so this file keeps the two ends, one row per
rail event. Both ends are null where the event has no time, since then no
window bounds it. The files are never published.
"""

from datetime import date

from .columns import Column, ColumnType

ARRIVAL_WINDOWS_PREFIX = "arrival_windows/"

ARRIVAL_WINDOW_COLUMNS = (
    Column("service_date", ColumnType.DATE),
    # The event's trip_key and stop_sequence, which name it in the event file.
    Column("trip_key", ColumnType.TEXT),
    Column("stop_sequence", ColumnType.INTEGER),
    # The prdt of the run's last ping before the change, as a UTC instant.
    Column("last_before", ColumnType.TIMESTAMP),
    # The prdt of the run's first ping after the change, as a UTC instant.
    Column("first_after", ColumnType.TIMESTAMP),
    # The version of the code that wrote the row.
    Column("pipeline_version", ColumnType.TEXT),
)


def rail_arrival_window_key(service_date: date) -> str:
    """The private rail arrival window file of one service date."""
    return f"{ARRIVAL_WINDOWS_PREFIX}rail/{service_date.isoformat()}.parquet"
