"""The rail event file of a service date, one row per trip per station it arrived at.

Stations are numbered in the order the trip arrived at them. Travel time runs
from the trip's arrival at its previous station to its arrival at this one,
since departures can't be seen, and is null when either is unknown. Departure,
dwell and the columns that need the trip's GTFS match are left null.

Route, platform and parent station are the date's GTFS IDs, each null where
the GTFS version has no match. A trip's direction is the one shared by the
version's trips on its route that stop at the trip's platforms, leaving out
platforms trips of both directions stop at. It is null when none of its
platforms has one direction, or when they disagree. The events left without
each ID are counted. A file that breaks an event rule is not stored, so the
date's earlier file stays.
"""

import logging
from dataclasses import dataclass
from datetime import date

import duckdb
from lamp_duck import identifier, parquet_rows, quote, write_parquet
from lamp_schemas import EVENT_COLUMNS, Mode, event_key
from lamp_storage import Store

from .day import Written
from .invariants import check_events
from .rail_day import GatheredRailDay
from .tables import GTFS_RAIL_PLATFORM_DIRECTIONS, RAIL_HEADWAYS, RAIL_STATION_ARRIVALS

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RailUnmatchedCounts:
    """How many events found no GTFS ID, and why trips found no direction.

    An event whose line has no route has no direction either, so it is
    counted only under routes.
    """

    route_events: int
    lines: int
    platform_events: int
    platforms: int
    direction_events: int
    trips_without_one_way_platform: int
    trips_with_disagreeing_platforms: int


class RailEventOutput:
    def __init__(self, store: Store, pipeline_version: str) -> None:
        self._store = store
        self._pipeline_version = pipeline_version

    @property
    def name(self) -> str:
        return "rail events"

    def write(self, gathered: GatheredRailDay) -> Written:
        path = gathered.folder / "rail_events.parquet"
        query = rail_event_query(gathered.day, gathered.static_version, self._pipeline_version)
        write_parquet(gathered.connection, query, path)
        check_events(gathered.connection, path)
        key = event_key(Mode.RAIL, gathered.day)
        self._store.put(key, path.read_bytes())
        _log_unmatched(gathered.day, _unmatched_counts(gathered.connection, gathered.day))
        return Written(key, parquet_rows(gathered.connection, path))


def _unmatched_counts(connection: duckdb.DuckDBPyConnection, day: date) -> RailUnmatchedCounts:
    row = connection.execute(f"{_matched(day)}\n{_COUNT_UNMATCHED}").fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no counts of rail events without GTFS IDs")
    return RailUnmatchedCounts(*row)


def _log_unmatched(day: date, counts: RailUnmatchedCounts) -> None:
    logger.info(
        "service date %s: %d rail events with no GTFS route among %d lines, "
        "%d with no GTFS platform among %d platforms, and %d with no GTFS direction, "
        "from %d trips with no platform of one direction and %d whose platforms disagree",
        day,
        counts.route_events,
        counts.lines,
        counts.platform_events,
        counts.platforms,
        counts.direction_events,
        counts.trips_without_one_way_platform,
        counts.trips_with_disagreeing_platforms,
    )


def rail_event_query(day: date, static_version: str | None, pipeline_version: str) -> str:
    """A query of the date's rail events, every column of the event schema in order and typed."""
    values = {
        **_EVENT_VALUES,
        "service_date": f"DATE {quote(day.isoformat())}",
        "static_version": "NULL" if static_version is None else quote(static_version),
        "pipeline_version": quote(pipeline_version),
    }
    columns = ",\n    ".join(
        f"CAST({values[column.name]} AS {column.type.duckdb_type}) AS {identifier(column.name)}"
        for column in EVENT_COLUMNS
    )
    order = f"{identifier('trip_key')}, {identifier('stop_sequence')}"
    # Names are constants and values quoted literals, so nothing is injected.
    return f"{_matched(day)}\nSELECT\n    {columns}\nFROM matched c\nORDER BY {order}"


# What each event column holds, other than those set by the date and version.
_EVENT_VALUES = {
    "mode": quote(Mode.RAIL.value),
    "route_id": "c.route_id",
    "direction_id": "c.direction_id",
    "trip_key": "c.trip_key",
    "trip_id": "NULL",
    "vehicle_label": "c.rn",
    "pattern_id": "NULL",
    "stop_id": "c.stop_id",
    "parent_station": "c.parent_station",
    "stop_sequence": "c.arrival_seq",
    "arrival_dt": "c.arrival_dt",
    "arrival_method": "c.arrival_method",
    "departure_dt": "NULL",
    "departure_method": "NULL",
    "travel_time_seconds": "date_diff('second', c.previous_arrival, c.arrival_dt)",
    "dwell_time_seconds": "NULL",
    "scheduled_travel_time": "NULL",
    "headway_seconds": "c.headway_seconds",
    "passenger_load": "NULL",
    "detoured": "NULL",
}


def _matched(day: date) -> str:
    """Name the date's arrivals as matched, each with its trip's direction and its headway.

    Each also carries how many directions its trip's one-way platforms name and
    the time of its trip's previous arrival. Arrivals of other dates' trips are
    left out, since they belong to those dates' files.
    """
    # Table names are constants and the date a quoted literal, so nothing is injected.
    return f"""
WITH date_arrivals AS (
    SELECT * FROM {RAIL_STATION_ARRIVALS} WHERE service_date = DATE {quote(day.isoformat())}
),
trip_directions AS (
    SELECT a.trip_key,
        count(DISTINCT d.direction_id) AS directions,
        min(d.direction_id) AS direction_id
    FROM date_arrivals a
    LEFT JOIN {GTFS_RAIL_PLATFORM_DIRECTIONS} d
        ON d.route_id = a.route_id AND d.stop_id = a.stop_id
    GROUP BY a.trip_key
),
matched AS (
    SELECT a.*, h.headway_seconds, t.directions,
        CASE WHEN t.directions = 1 THEN t.direction_id END AS direction_id,
        lag(a.arrival_dt) OVER (PARTITION BY a.trip_key ORDER BY a.arrival_seq)
            AS previous_arrival
    FROM date_arrivals a
    JOIN trip_directions t USING (trip_key)
    LEFT JOIN {RAIL_HEADWAYS} h USING (trip_key, arrival_seq)
)"""  # noqa: S608


_NO_ROUTE = "route_id IS NULL"
_NO_PLATFORM = "stop_id IS NULL"
_NO_DIRECTION = "route_id IS NOT NULL AND direction_id IS NULL"

_COUNT_UNMATCHED = f"""
SELECT count(*) FILTER (WHERE {_NO_ROUTE}), count(DISTINCT line) FILTER (WHERE {_NO_ROUTE}),
    count(*) FILTER (WHERE {_NO_PLATFORM}),
    count(DISTINCT platform) FILTER (WHERE {_NO_PLATFORM}),
    count(*) FILTER (WHERE {_NO_DIRECTION}),
    count(DISTINCT trip_key) FILTER (WHERE {_NO_DIRECTION} AND directions = 0),
    count(DISTINCT trip_key) FILTER (WHERE {_NO_DIRECTION} AND directions > 1)
FROM matched
"""  # noqa: S608
