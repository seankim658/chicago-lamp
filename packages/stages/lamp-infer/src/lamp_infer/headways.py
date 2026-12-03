"""The headway of each bus departure, the time since the bus before it left the same stop.

Buses are compared at each stop by route and direction, whatever their
pattern, so a branch's buses count toward the trunk stops it shares. A
departure's headway runs from the latest earlier departure of the service
date's buses there, with buses that left in the same second taken in trip
order. A departure without a route or direction has no headway, and nor does
the first there on the date.

A headway is also null when another bus could have left the stop between the
two unseen, since the true headway would then be shorter. That is so when a
bus of the date passed the stop at a time its pings can't tell, at some point
between its trip's last known time before the stop and first known time after
it, or when its direction is unknown. It is so too when a bus on a trip of
another service date was in service on the route at any time between the two,
since that date's crossings are not worked out with this one's.
"""

from dataclasses import dataclass
from datetime import date

import duckdb

from .tables import (
    BUS_HEADWAYS,
    BUS_PINGS,
    BUS_SEGMENT_JOURNEYS,
    BUS_STOP_CROSSINGS,
    BUS_TRIP_PINGS,
)


@dataclass(frozen=True)
class HeadwayCounts:
    """How many departures have a headway, and why the others don't.

    Each departure without one is counted under the first reason that
    applies, in the order of the fields.
    """

    departures: int
    headways: int
    without_direction: int
    first_at_stop: int
    unseen_bus_between: int
    other_service_date_between: int


def build_headways(connection: duckdb.DuckDBPyConnection, day: date) -> HeadwayCounts:
    """Create the headway table from the stop crossing, journey and ping tables."""
    connection.execute(_CREATE_WINDOWS)
    connection.execute(_CREATE_OTHER_TRIPS, [day.isoformat()])
    connection.execute(_CREATE_HEADWAYS)
    row = connection.execute(_COUNT).fetchone()
    for table in (_WINDOWS, _OTHER_TRIPS):
        connection.execute(f"DROP TABLE {table}")
    if row is None:
        raise duckdb.Error("DuckDB returned no counts of headways")
    return HeadwayCounts(*row)


# Every query below is built from constants, with the date passed as a
# parameter, so nothing is injected.

_WINDOWS = "bus_crossing_windows"
_OTHER_TRIPS = "bus_other_date_trips"
_SEGMENT = "tatripid, vid, segment"

# Each crossing with the earliest and latest its bus can have passed the stop:
# after its segment's first ping and its trip's last known time before the
# stop, and before its segment's last ping and its trip's first known time
# after it. A crossing with times passed at its departure.
_CREATE_WINDOWS = f"""
CREATE TEMP TABLE {_WINDOWS} AS
WITH segments AS (
    SELECT {_SEGMENT}, min(tmstmp_utc) AS first_ping, max(tmstmp_utc) AS last_ping
    FROM {BUS_TRIP_PINGS}
    GROUP BY {_SEGMENT}
)
SELECT x.tatripid, x.vid, x.segment, x.stop_seq, x.stpid, x.rt, x.rtdir, x.departure_dt,
    coalesce(x.departure_dt, greatest(
        s.first_ping, max(greatest(x.arrival_dt, x.departure_dt)) OVER earlier
    )) AS earliest,
    coalesce(x.departure_dt, least(
        s.last_ping, min(least(x.arrival_dt, x.departure_dt)) OVER later
    )) AS latest
FROM {BUS_STOP_CROSSINGS} x
JOIN segments s USING ({_SEGMENT})
JOIN {BUS_SEGMENT_JOURNEYS} u USING ({_SEGMENT})
WINDOW
    earlier AS (
        PARTITION BY x.tatripid, x.vid, u.journey_start ORDER BY x.segment, x.stop_seq
        ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
    ),
    later AS (
        PARTITION BY x.tatripid, x.vid, u.journey_start ORDER BY x.segment, x.stop_seq
        ROWS BETWEEN 1 FOLLOWING AND UNBOUNDED FOLLOWING
    )
"""  # noqa: S608

# When each trip of another service date was in service on each route.
_CREATE_OTHER_TRIPS = f"""
CREATE TEMP TABLE {_OTHER_TRIPS} AS
SELECT rt, min(tmstmp_utc) AS first_ping, max(tmstmp_utc) AS last_ping
FROM {BUS_PINGS}
WHERE stsd <> ? AND tatripid IS NOT NULL AND rt IS NOT NULL AND tmstmp_utc IS NOT NULL
GROUP BY tatripid, vid, stsd, rt
"""  # noqa: S608

_KNOWN = "departure_dt IS NOT NULL AND rt IS NOT NULL AND rtdir IS NOT NULL"

# A crossing whose bus may have left the stop at an unknown time in a direction
# that may be the departure's.
_UNSEEN_BETWEEN = f"""EXISTS (
    SELECT 1 FROM {_WINDOWS} w
    WHERE (w.departure_dt IS NULL OR w.rtdir IS NULL)
        AND w.stpid = d.stpid AND w.rt = d.rt AND (w.rtdir IS NULL OR w.rtdir = d.rtdir)
        AND w.earliest <= d.departure_dt AND w.latest >= d.previous_departure
)"""  # noqa: S608

_OTHER_DATE_BETWEEN = f"""EXISTS (
    SELECT 1 FROM {_OTHER_TRIPS} o
    WHERE o.rt = d.rt
        AND o.first_ping <= d.departure_dt AND o.last_ping >= d.previous_departure
)"""  # noqa: S608

_CREATE_HEADWAYS = f"""
CREATE TABLE {BUS_HEADWAYS} AS
WITH departures AS (
    SELECT *, lag(departure_dt) OVER (
        PARTITION BY stpid, rt, rtdir
        ORDER BY departure_dt, tatripid, vid, segment, stop_seq
    ) AS previous_departure
    FROM {_WINDOWS}
    WHERE {_KNOWN}
),
reasons AS (
    SELECT d.*,
        CASE WHEN d.previous_departure IS NULL THEN 'first_at_stop'
            WHEN {_UNSEEN_BETWEEN} THEN 'unseen_bus_between'
            WHEN {_OTHER_DATE_BETWEEN} THEN 'other_service_date_between'
            END AS no_headway
    FROM departures d
)
SELECT {_SEGMENT}, stop_seq, no_headway,
    CASE WHEN no_headway IS NULL
        THEN date_diff('second', previous_departure, departure_dt) END AS headway_seconds
FROM reasons
ORDER BY {_SEGMENT}, stop_seq
"""  # noqa: S608

_COUNT = f"""
SELECT
    (SELECT count(*) FROM {_WINDOWS} WHERE departure_dt IS NOT NULL),
    count(*) FILTER (WHERE headway_seconds IS NOT NULL),
    (SELECT count(*) FROM {_WINDOWS} WHERE departure_dt IS NOT NULL AND NOT ({_KNOWN})),
    count(*) FILTER (WHERE no_headway = 'first_at_stop'),
    count(*) FILTER (WHERE no_headway = 'unseen_bus_between'),
    count(*) FILTER (WHERE no_headway = 'other_service_date_between')
FROM {BUS_HEADWAYS}
"""  # noqa: S608
