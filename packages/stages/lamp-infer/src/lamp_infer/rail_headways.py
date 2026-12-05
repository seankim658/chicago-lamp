"""The headway of each rail arrival, the time since the train before it reached the same platform.

Trains are compared at each GTFS platform by GTFS route. A platform serves one
direction, so trains going opposite ways, including the two halves of a Loop
trip, never count as following each other. An arrival's headway runs from the
latest earlier arrival of the service date's trains there, with trains that
arrived in the same second taken in trip order. An arrival without a time,
route or platform has no headway, and nor does the first there on the date.

A headway is also null when another train could have reached the platform
between the two unseen, since the true headway would then be shorter. That is
so when a train of the date reached the platform at a time its pings can't
tell, between the ping before its change of next station and the ping after.
It is so too when a train on a trip of another service date was on the line at
any time between the two. Such a trip runs from its first ping to its last, or
to the next ping of its run when that comes within the gap that still times an
arrival, since the trip's last station is reached only as that ping comes in.
"""

from dataclasses import dataclass

import duckdb

from .rail_arrivals import GAP_LIMIT_SECONDS
from .tables import RAIL_HEADWAYS, RAIL_OTHER_DATE_TRIPS, RAIL_STATION_ARRIVALS


@dataclass(frozen=True)
class RailHeadwayCounts:
    """How many timed arrivals have a headway, and why the others don't.

    Each timed arrival without one is counted under the first reason that
    applies, in the order of the fields.
    """

    timed_arrivals: int
    headways: int
    without_route_or_platform: int
    first_at_platform: int
    unseen_train_between: int
    other_service_date_between: int


def build_rail_headways(connection: duckdb.DuckDBPyConnection) -> RailHeadwayCounts:
    """Create the rail headway table from the station arrival and other-date trip tables."""
    connection.execute(_CREATE_HEADWAYS)
    row = connection.execute(_COUNT).fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no counts of rail headways")
    return RailHeadwayCounts(*row)


# Every query below is built from constants, so nothing is injected.

_KNOWN = "arrival_dt IS NOT NULL AND route_id IS NOT NULL AND stop_id IS NOT NULL"

# A train of the date that reached the platform at an unknown time that could
# fall between the two arrivals. A trip is never counted as passing between
# itself and another, so a station it named twice can't null its own headway.
_UNSEEN_BETWEEN = f"""EXISTS (
    SELECT 1 FROM {RAIL_STATION_ARRIVALS} u
    WHERE u.arrival_dt IS NULL
        AND u.route_id = a.route_id AND u.stop_id = a.stop_id
        AND u.trip_key <> a.trip_key AND u.trip_key <> a.previous_trip_key
        AND u.last_before <= a.arrival_dt AND u.first_after >= a.previous_arrival
)"""  # noqa: S608

_OTHER_TRIP_END = f"""CASE
    WHEN date_diff('second', o.last_ping, o.next_ping) <= {GAP_LIMIT_SECONDS} THEN o.next_ping
    ELSE o.last_ping
END"""

_OTHER_DATE_BETWEEN = f"""EXISTS (
    SELECT 1 FROM {RAIL_OTHER_DATE_TRIPS} o
    WHERE lower(o.line) = lower(a.route_id)
        AND o.first_ping <= a.arrival_dt AND {_OTHER_TRIP_END} >= a.previous_arrival
)"""  # noqa: S608

_CREATE_HEADWAYS = f"""
CREATE TABLE {RAIL_HEADWAYS} AS
WITH arrivals AS (
    SELECT trip_key, arrival_seq, route_id, stop_id, arrival_dt,
        lag(arrival_dt) OVER platform_order AS previous_arrival,
        lag(trip_key) OVER platform_order AS previous_trip_key
    FROM {RAIL_STATION_ARRIVALS}
    WHERE {_KNOWN}
    WINDOW platform_order AS (
        PARTITION BY route_id, stop_id ORDER BY arrival_dt, trip_key, arrival_seq
    )
),
reasons AS (
    SELECT a.*,
        CASE WHEN a.previous_arrival IS NULL THEN 'first_at_platform'
            WHEN {_UNSEEN_BETWEEN} THEN 'unseen_train_between'
            WHEN {_OTHER_DATE_BETWEEN} THEN 'other_service_date_between'
            END AS no_headway
    FROM arrivals a
)
SELECT trip_key, arrival_seq, no_headway,
    CASE WHEN no_headway IS NULL
        THEN date_diff('second', previous_arrival, arrival_dt) END AS headway_seconds
FROM reasons
ORDER BY trip_key, arrival_seq
"""  # noqa: S608

_COUNT = f"""
SELECT
    (SELECT count(*) FROM {RAIL_STATION_ARRIVALS} WHERE arrival_dt IS NOT NULL),
    count(*) FILTER (WHERE headway_seconds IS NOT NULL),
    (SELECT count(*) FROM {RAIL_STATION_ARRIVALS} WHERE arrival_dt IS NOT NULL AND NOT ({_KNOWN})),
    count(*) FILTER (WHERE no_headway = 'first_at_platform'),
    count(*) FILTER (WHERE no_headway = 'unseen_train_between'),
    count(*) FILTER (WHERE no_headway = 'other_service_date_between')
FROM {RAIL_HEADWAYS}
"""  # noqa: S608
