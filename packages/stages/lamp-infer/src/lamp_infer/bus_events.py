"""The bus event file of a service date, one row per journey per stop it passed.

Each journey is a trip of its own in the file. Its key is built from its
service date, tatripid, vid and the UTC instant of its first ping, written as
`YYYYMMDDTHHMMSSZ`, so the same pings always give the same keys. Stops are
numbered in the order the journey passed them, across every pattern it ran on.
Travel time runs from the previous stop's departure to this stop's arrival,
within one journey, and is null when either is unknown. Passenger load is the
last one a ping of the bus reported at or before its departure from the stop.
Headway is the time since the bus before it on its route and direction left
the stop, and null where the pings can't tell which bus that was. Route, stop
and direction are the date's GTFS IDs, each null where the GTFS version has no
match for Bus Tracker's or the date has no version, and the events left
without one are counted. The trip ID is the GTFS trip the journey was matched
to, null when it has none. A stop's scheduled times are the matched trip's at
the same stop, the one nearest the stop's own time when the trip stops there
more than once. Scheduled travel time runs from the previous stop's scheduled
departure to this stop's scheduled arrival, and is null when the schedule
has the two stops the other way round. Arrival delay runs from the
scheduled arrival to the observed one, positive when late. The scheduled
arrival and the trip's scheduled start count from the start of the service
date, so a trip the schedule lists on the next date keeps counting past
midnight. A file that breaks an event rule is not stored, so the date's
earlier file stays.
"""

import logging
from dataclasses import dataclass
from datetime import date

import duckdb
from lamp_duck import identifier, parquet_rows, quote, write_parquet
from lamp_schemas import EVENT_COLUMNS, Mode, event_key
from lamp_storage import Store

from .bus_day import GatheredBusDay
from .day import Written
from .gtfs_times import service_date_seconds
from .invariants import check_events
from .tables import (
    BUS_CROSSING_STOP_TIMES,
    BUS_HEADWAYS,
    BUS_JOURNEY_TRIPS,
    BUS_SEGMENT_JOURNEYS,
    BUS_STOP_CROSSINGS,
    BUS_TRIP_PINGS,
    BUS_TRIP_STOP_TIMES,
    GTFS_BUS_DIRECTIONS,
    GTFS_BUS_ROUTES,
    GTFS_STOPS,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UnmatchedCounts:
    """How many events found no GTFS ID, and among how many distinct Bus Tracker values.

    An event whose route has no match has no direction either, so it is
    counted only under routes.
    """

    route_events: int
    routes: int
    stop_events: int
    stops: int
    direction_events: int
    directions: int


class BusEventOutput:
    def __init__(self, store: Store, pipeline_version: str) -> None:
        self._store = store
        self._pipeline_version = pipeline_version

    @property
    def name(self) -> str:
        return "bus events"

    def write(self, gathered: GatheredBusDay) -> Written:
        gathered.connection.execute(_CREATE_STOP_TIMES)
        path = gathered.folder / "bus_events.parquet"
        query = bus_event_query(gathered.day, gathered.static_version, self._pipeline_version)
        write_parquet(gathered.connection, query, path)
        check_events(gathered.connection, path)
        key = event_key(Mode.BUS, gathered.day)
        self._store.put(key, path.read_bytes())
        _log_unmatched(gathered.day, _unmatched_counts(gathered.connection))
        return Written(key, parquet_rows(gathered.connection, path))


def _unmatched_counts(connection: duckdb.DuckDBPyConnection) -> UnmatchedCounts:
    row = connection.execute(f"{_MATCHED}\n{_COUNT_UNMATCHED}").fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no counts of events without GTFS IDs")
    return UnmatchedCounts(*row)


def _log_unmatched(day: date, counts: UnmatchedCounts) -> None:
    logger.info(
        "service date %s: %d bus events with no GTFS route among %d routes, "
        "%d with no GTFS stop among %d stops, "
        "%d with no GTFS direction among %d route directions",
        day,
        counts.route_events,
        counts.routes,
        counts.stop_events,
        counts.stops,
        counts.direction_events,
        counts.directions,
    )


def bus_event_query(day: date, static_version: str | None, pipeline_version: str) -> str:
    """A query of the date's bus events, every column of the event schema in order and typed."""
    values = {
        **_EVENT_VALUES,
        "service_date": f"DATE {quote(day.isoformat())}",
        "trip_key": (
            f"{quote(day.isoformat())} || ':' || c.tatripid || ':' || c.vid || ':' || "
            "strftime(timezone('UTC', c.journey_start), '%Y%m%dT%H%M%SZ')"
        ),
        "start_time": service_date_seconds(day, "c.scheduled_start"),
        "scheduled_arrival_time": service_date_seconds(day, "c.scheduled_arrival"),
        "static_version": "NULL" if static_version is None else quote(static_version),
        "pipeline_version": quote(pipeline_version),
    }
    columns = ",\n    ".join(
        f"CAST({values[column.name]} AS {column.type.duckdb_type}) AS {identifier(column.name)}"
        for column in EVENT_COLUMNS
    )
    order = f"{identifier('trip_key')}, {identifier('stop_sequence')}"
    # Names are constants and values quoted literals, so nothing is injected.
    return f"{_SCHEDULED}\nSELECT\n    {columns}\nFROM scheduled c\n{_LOAD_JOIN}\nORDER BY {order}"


# What each event column holds, other than those set by the date and version.
_EVENT_VALUES = {
    "mode": quote(Mode.BUS.value),
    "route_id": "c.gtfs_route_id",
    "direction_id": "c.gtfs_direction_id",
    "direction": "c.gtfs_direction",
    "direction_destination": "c.destination",
    "trip_id": "c.gtfs_trip_id",
    "stop_count": "c.stop_count",
    "vehicle_label": "c.vid",
    "pattern_id": "CAST(c.pid AS VARCHAR)",
    "stop_id": "c.gtfs_stop_id",
    "parent_station": "NULL",
    "stop_sequence": "c.stop_sequence",
    "arrival_dt": "c.arrival_dt",
    "arrival_method": "c.arrival_method",
    "departure_dt": "c.departure_dt",
    "departure_method": "c.departure_method",
    "travel_time_seconds": "date_diff('second', c.previous_departure, c.arrival_dt)",
    "dwell_time_seconds": "c.dwell_time_seconds",
    "scheduled_travel_time": (
        "CASE WHEN c.previous_scheduled_departure <= c.scheduled_arrival THEN "
        "date_diff('second', c.previous_scheduled_departure, c.scheduled_arrival) END"
    ),
    "arrival_delay_seconds": "date_diff('second', c.scheduled_arrival, c.arrival_dt)",
    "headway_seconds": "c.headway_seconds",
    "scheduled_headway_seconds": "c.scheduled_headway_seconds",
    "passenger_load": "load.psgld",
    "detoured": "c.detoured",
}

# Each crossing with its segment's journey, its place in the journey and how
# many stops the journey has, the previous stop's departure, its headway, the
# GTFS IDs of its route, stop and direction, and its journey's GTFS trip.
_MATCHED = f"""
WITH numbered AS (
    SELECT x.*, u.journey_start,
        row_number() OVER journey_order AS stop_sequence,
        count(*) OVER (PARTITION BY x.tatripid, x.vid, u.journey_start) AS stop_count,
        lag(x.departure_dt) OVER journey_order AS previous_departure
    FROM {BUS_STOP_CROSSINGS} x
    JOIN {BUS_SEGMENT_JOURNEYS} u USING (tatripid, vid, segment)
    WINDOW journey_order AS (
        PARTITION BY x.tatripid, x.vid, u.journey_start ORDER BY x.segment, x.stop_seq
    )
),
matched AS (
    SELECT n.*, h.headway_seconds, gr.route_id AS gtfs_route_id, gs.stop_id AS gtfs_stop_id,
        gd.direction_id AS gtfs_direction_id, gd.direction AS gtfs_direction,
        jt.trip_id AS gtfs_trip_id, jt.gtfs_date, jt.scheduled_start, jt.destination
    FROM numbered n
    LEFT JOIN {BUS_HEADWAYS} h USING (tatripid, vid, segment, stop_seq)
    LEFT JOIN {GTFS_BUS_ROUTES} gr ON gr.route_id = n.rt
    LEFT JOIN {GTFS_STOPS} gs ON gs.stop_id = n.stpid
    LEFT JOIN {GTFS_BUS_DIRECTIONS} gd ON gd.route_id = n.rt AND gd.rtdir = n.rtdir
    LEFT JOIN {BUS_JOURNEY_TRIPS} jt USING (tatripid, vid, journey_start)
)"""  # noqa: S608

# The matched trip's stop time at each crossing's stop, the one nearest the
# crossing's own time when the trip stops there more than once. It is a table
# of its own because finding it inside the event query can pass the memory limit.
_CREATE_STOP_TIMES = f"""
CREATE TABLE {BUS_CROSSING_STOP_TIMES} AS
WITH options AS (
    SELECT x.tatripid, x.vid, x.segment, x.stop_seq,
        coalesce(x.arrival_dt, x.departure_dt) AS event_time,
        {{
            'arrival': st.scheduled_arrival,
            'departure': st.scheduled_departure,
            'headway': st.scheduled_headway_seconds
        }} AS stop_time,
        coalesce(st.scheduled_arrival, st.scheduled_departure) AS stop_time_instant
    FROM {BUS_STOP_CROSSINGS} x
    JOIN {BUS_SEGMENT_JOURNEYS} u USING (tatripid, vid, segment)
    JOIN {BUS_JOURNEY_TRIPS} jt USING (tatripid, vid, journey_start)
    JOIN {BUS_TRIP_STOP_TIMES} st
        ON st.trip_id = jt.trip_id AND st.gtfs_date = jt.gtfs_date AND st.stop_id = x.stpid
    WHERE x.stpid IN (SELECT stop_id FROM {GTFS_STOPS})
),
chosen AS (
    SELECT tatripid, vid, segment, stop_seq,
        CASE
            WHEN count(*) = 1 THEN any_value(stop_time)
            WHEN any_value(event_time) IS NOT NULL THEN
                arg_min(stop_time, abs(epoch(stop_time_instant) - epoch(event_time)))
        END AS stop_time
    FROM options
    GROUP BY tatripid, vid, segment, stop_seq
)
SELECT tatripid, vid, segment, stop_seq, stop_time.arrival AS scheduled_arrival,
    stop_time.departure AS scheduled_departure, stop_time.headway AS scheduled_headway_seconds
FROM chosen
"""  # noqa: S608

# Each matched crossing with its scheduled times here and at the previous stop.
_SCHEDULED = f"""{_MATCHED},
scheduled AS (
    SELECT m.*, s.scheduled_arrival, s.scheduled_headway_seconds,
        lag(s.scheduled_departure) OVER journey_order AS previous_scheduled_departure
    FROM matched m
    LEFT JOIN {BUS_CROSSING_STOP_TIMES} s USING (tatripid, vid, segment, stop_seq)
    WINDOW journey_order AS (
        PARTITION BY m.tatripid, m.vid, m.journey_start ORDER BY m.stop_sequence
    )
)"""  # noqa: S608

_NO_ROUTE = "gtfs_route_id IS NULL"
_NO_STOP = "gtfs_stop_id IS NULL"
_NO_DIRECTION = "gtfs_route_id IS NOT NULL AND gtfs_direction_id IS NULL"

_COUNT_UNMATCHED = f"""
SELECT count(*) FILTER (WHERE {_NO_ROUTE}), count(DISTINCT rt) FILTER (WHERE {_NO_ROUTE}),
    count(*) FILTER (WHERE {_NO_STOP}), count(DISTINCT stpid) FILTER (WHERE {_NO_STOP}),
    count(*) FILTER (WHERE {_NO_DIRECTION}),
    count(DISTINCT (rt, rtdir)) FILTER (WHERE {_NO_DIRECTION})
FROM matched
"""  # noqa: S608

# The trip's last ping at or before its departure from each stop.
_LOAD_JOIN = f"""ASOF LEFT JOIN {BUS_TRIP_PINGS} load
    ON load.tatripid = c.tatripid AND load.vid = c.vid AND c.departure_dt >= load.tmstmp_utc"""
