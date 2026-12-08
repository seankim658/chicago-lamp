"""The rail arrival window file of a service date, one row per rail event.

An event's window is the prdt of its run's last ping before the change of
next station and of its first ping after, whose midpoint is its arrival time.
An event without a time has no window, so both ends are null. The rows name
their events by trip_key and stop_sequence, as the date's event file does.
"""

from datetime import date

from lamp_duck import identifier, parquet_rows, quote, write_parquet
from lamp_schemas import ARRIVAL_WINDOW_COLUMNS, rail_arrival_window_key
from lamp_storage import Store

from .day import Written
from .rail_day import GatheredRailDay
from .tables import RAIL_STATION_ARRIVALS


class RailArrivalWindowOutput:
    def __init__(self, store: Store, pipeline_version: str) -> None:
        self._store = store
        self._pipeline_version = pipeline_version

    @property
    def name(self) -> str:
        return "rail arrival windows"

    def write(self, gathered: GatheredRailDay) -> Written:
        path = gathered.folder / "rail_arrival_windows.parquet"
        query = rail_arrival_window_query(gathered.day, self._pipeline_version)
        write_parquet(gathered.connection, query, path)
        key = rail_arrival_window_key(gathered.day)
        self._store.put(key, path.read_bytes())
        return Written(key, parquet_rows(gathered.connection, path))


def rail_arrival_window_query(day: date, pipeline_version: str) -> str:
    """A query of the date's arrival windows, every column of the window schema in order."""
    values = {
        **_WINDOW_VALUES,
        "service_date": f"DATE {quote(day.isoformat())}",
        "pipeline_version": quote(pipeline_version),
    }
    columns = ",\n    ".join(
        f"CAST({values[column.name]} AS {column.type.duckdb_type}) AS {identifier(column.name)}"
        for column in ARRIVAL_WINDOW_COLUMNS
    )
    order = f"{identifier('trip_key')}, {identifier('stop_sequence')}"
    where = f"service_date = DATE {quote(day.isoformat())}"
    # Names are constants and values quoted literals, so nothing is injected.
    return f"SELECT\n    {columns}\nFROM {RAIL_STATION_ARRIVALS}\nWHERE {where}\nORDER BY {order}"


# What each window column holds, other than those set by the date and version.
_WINDOW_VALUES = {
    "trip_key": "trip_key",
    "stop_sequence": "arrival_seq",
    "last_before": "CASE WHEN arrival_dt IS NOT NULL THEN last_before END",
    "first_after": "CASE WHEN arrival_dt IS NOT NULL THEN first_after END",
}
