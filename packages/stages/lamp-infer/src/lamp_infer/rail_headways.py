"""The headway of each rail arrival, the time since the train before it reached the same platform.

Trains are compared at each GTFS platform by GTFS route. A platform serves one
direction, so trains going opposite ways, including the two halves of a Loop
trip, never count as following each other. An arrival's headway runs from the
latest earlier arrival there, whatever the service date of that train's trip,
with trains that arrived in the same second taken in trip order. An arrival
without a time, route or platform has no headway, and nor does the first there
in the pings read. Nor does an arrival more than an hour after the train before,
since such a gap is a break in service, such as a line's overnight shutdown,
rather than a wait.

A headway is also null when another train could have reached the platform
between the two unseen, since the true headway would then be shorter. That is
so when a train reached the platform at a time its pings can't tell, between
the ping before its change of next station and the ping after. A train whose
pings stop for longer than a trip may pause has left service, so it could
have arrived only that long after its last ping, not at any time until its
run number comes back. Only the service date's headways are kept and counted.
"""

from dataclasses import dataclass
from datetime import date

import duckdb

from .rail_trips import OUT_OF_SERVICE_MINUTES
from .tables import RAIL_HEADWAYS, RAIL_STATION_ARRIVALS

# A gap longer than this since the train before is a break in service, not a headway.
LONG_GAP_MINUTES = 60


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
    after_long_gap: int
    unseen_train_between: int


def build_rail_headways(connection: duckdb.DuckDBPyConnection, day: date) -> RailHeadwayCounts:
    """Create the service date's rail headway table from every date's station arrivals."""
    connection.execute(_CREATE_HEADWAYS, [day])
    row = connection.execute(_COUNT, [day, day]).fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no counts of rail headways")
    return RailHeadwayCounts(*row)


# Every query below is built from constants, with values passed as parameters,
# so nothing is injected.

_KNOWN = "arrival_dt IS NOT NULL AND route_id IS NOT NULL AND stop_id IS NOT NULL"

# A train that reached the platform at an unknown time that could fall between
# the two arrivals, no later than a trip's longest pause after its last ping.
# A trip is never counted as passing between itself and another, so a station
# it named twice can't null its own headway.
_UNSEEN_BETWEEN = f"""EXISTS (
    SELECT 1 FROM {RAIL_STATION_ARRIVALS} u
    WHERE u.arrival_dt IS NULL
        AND u.route_id = a.route_id AND u.stop_id = a.stop_id
        AND u.trip_key <> a.trip_key AND u.trip_key <> a.previous_trip_key
        AND u.last_before <= a.arrival_dt
        AND least(u.first_after, u.last_before + to_minutes({OUT_OF_SERVICE_MINUTES}))
            >= a.previous_arrival
)"""  # noqa: S608

_CREATE_HEADWAYS = f"""
CREATE TABLE {RAIL_HEADWAYS} AS
WITH arrivals AS (
    SELECT service_date, trip_key, arrival_seq, route_id, stop_id, arrival_dt,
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
            WHEN date_diff('second', a.previous_arrival, a.arrival_dt)
                > {LONG_GAP_MINUTES * 60} THEN 'after_long_gap'
            WHEN {_UNSEEN_BETWEEN} THEN 'unseen_train_between'
            END AS no_headway
    FROM arrivals a
    WHERE a.service_date = ?
)
SELECT trip_key, arrival_seq, no_headway,
    CASE WHEN no_headway IS NULL
        THEN date_diff('second', previous_arrival, arrival_dt) END AS headway_seconds
FROM reasons
ORDER BY trip_key, arrival_seq
"""  # noqa: S608

_DATE_TIMED = f"{RAIL_STATION_ARRIVALS} WHERE service_date = ? AND arrival_dt IS NOT NULL"

_COUNT = f"""
SELECT
    (SELECT count(*) FROM {_DATE_TIMED}),
    count(*) FILTER (WHERE headway_seconds IS NOT NULL),
    (SELECT count(*) FROM {_DATE_TIMED} AND NOT ({_KNOWN})),
    count(*) FILTER (WHERE no_headway = 'first_at_platform'),
    count(*) FILTER (WHERE no_headway = 'after_long_gap'),
    count(*) FILTER (WHERE no_headway = 'unseen_train_between')
FROM {RAIL_HEADWAYS}
"""  # noqa: S608
