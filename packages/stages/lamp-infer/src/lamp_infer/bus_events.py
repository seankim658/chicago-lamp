"""The bus event file of a service date, one row per journey per stop it passed.

Each journey is a trip of its own in the file. Its key is built from its
service date, tatripid, vid and the UTC instant of its first ping, written as
`YYYYMMDDTHHMMSSZ`, so the same pings always give the same keys. Stops are
numbered in the order the journey passed them, across every pattern it ran on.
Travel time runs from the previous stop's departure to this stop's arrival,
within one journey, and is null when either is unknown. Passenger load is the
last one a ping of the bus reported at or before its departure from the stop.
Route and stop are Bus Tracker's IDs. The columns that need the trip's GTFS
match are left null. A file that breaks an event rule is not stored, so the
date's earlier file stays.
"""

from datetime import date

from lamp_duck import identifier, parquet_rows, quote, write_parquet
from lamp_schemas import EVENT_COLUMNS, Mode, event_key
from lamp_storage import Store

from .day import GatheredServiceDay, Written
from .invariants import check_events
from .tables import BUS_SEGMENT_JOURNEYS, BUS_STOP_CROSSINGS, BUS_TRIP_PINGS


class BusEventOutput:
    def __init__(self, store: Store, pipeline_version: str) -> None:
        self._store = store
        self._pipeline_version = pipeline_version

    @property
    def name(self) -> str:
        return "bus events"

    def write(self, gathered: GatheredServiceDay) -> Written:
        path = gathered.folder / "bus_events.parquet"
        query = bus_event_query(gathered.day, gathered.static_version, self._pipeline_version)
        write_parquet(gathered.connection, query, path)
        check_events(gathered.connection, path)
        key = event_key(Mode.BUS, gathered.day)
        self._store.put(key, path.read_bytes())
        return Written(key, parquet_rows(gathered.connection, path))


def bus_event_query(day: date, static_version: str | None, pipeline_version: str) -> str:
    """A query of the date's bus events, every column of the event schema in order and typed."""
    values = {
        **_EVENT_VALUES,
        "service_date": f"DATE {quote(day.isoformat())}",
        "trip_key": (
            f"{quote(day.isoformat())} || ':' || c.tatripid || ':' || c.vid || ':' || "
            "strftime(timezone('UTC', c.journey_start), '%Y%m%dT%H%M%SZ')"
        ),
        "static_version": "NULL" if static_version is None else quote(static_version),
        "pipeline_version": quote(pipeline_version),
    }
    columns = ",\n    ".join(
        f"CAST({values[column.name]} AS {column.type.duckdb_type}) AS {identifier(column.name)}"
        for column in EVENT_COLUMNS
    )
    order = f"{identifier('trip_key')}, {identifier('stop_sequence')}"
    # Names are constants and values quoted literals, so nothing is injected.
    return f"{_NUMBERED}\nSELECT\n    {columns}\nFROM numbered c\n{_LOAD_JOIN}\nORDER BY {order}"


# What each event column holds, other than those set by the date and version.
_EVENT_VALUES = {
    "mode": quote(Mode.BUS.value),
    "route_id": "c.rt",
    "direction_id": "NULL",
    "trip_id": "NULL",
    "vehicle_label": "c.vid",
    "pattern_id": "CAST(c.pid AS VARCHAR)",
    "stop_id": "c.stpid",
    "parent_station": "NULL",
    "stop_sequence": "c.stop_sequence",
    "arrival_dt": "c.arrival_dt",
    "arrival_method": "c.arrival_method",
    "departure_dt": "c.departure_dt",
    "departure_method": "c.departure_method",
    "travel_time_seconds": "date_diff('second', c.previous_departure, c.arrival_dt)",
    "dwell_time_seconds": "c.dwell_time_seconds",
    "scheduled_travel_time": "NULL",
    "headway_seconds": "NULL",
    "passenger_load": "load.psgld",
    "detoured": "c.detoured",
}

# Each crossing with its segment's route and journey, its place in the journey
# and the previous stop's departure.
_NUMBERED = f"""
WITH routes AS (
    SELECT tatripid, vid, segment, arg_min(rt, tmstmp_utc) AS rt
    FROM {BUS_TRIP_PINGS}
    GROUP BY tatripid, vid, segment
),
numbered AS (
    SELECT x.*, r.rt, u.journey_start,
        row_number() OVER journey_order AS stop_sequence,
        lag(x.departure_dt) OVER journey_order AS previous_departure
    FROM {BUS_STOP_CROSSINGS} x
    JOIN routes r USING (tatripid, vid, segment)
    JOIN {BUS_SEGMENT_JOURNEYS} u USING (tatripid, vid, segment)
    WINDOW journey_order AS (
        PARTITION BY x.tatripid, x.vid, u.journey_start ORDER BY x.segment, x.stop_seq
    )
)"""  # noqa: S608

# The trip's last ping at or before its departure from each stop.
_LOAD_JOIN = f"""ASOF LEFT JOIN {BUS_TRIP_PINGS} load
    ON load.tatripid = c.tatripid AND load.vid = c.vid AND c.departure_dt >= load.tmstmp_utc"""
