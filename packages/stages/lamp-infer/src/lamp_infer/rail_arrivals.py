"""When each rail trip reached each station, from the changes of its next station.

Train Tracker names the station a train is heading for. That name moves on to
the following station as the train reaches it, so each change of a run's next
station is an arrival at the station it named before. The arrival belongs to
the trip of the ping before the change, and its platform is the one that ping
named. Its time is the midpoint between the prdt of that ping and of the next,
to the whole second, as prdt is, since the train arrived somewhere between
them. When the two pings are too far apart, the train arrived at a time they
can't tell, so the time is null. So is the time of a change into a ping that
starts a trip at a platform its run named before, since the run number may
have moved to another train there. A run's last ping names a station it was
never seen to reach, so it gives no arrival.

Train Tracker sometimes names the station after next, then goes back. When a
trip's next station moves from one station to another and its next change
goes straight back to the first within the same trip, neither change says
when the train arrived anywhere. The first station's arrival then comes only
from the change that finally leaves it, and the second keeps its arrival with
no time. A change straight back that starts a new trip is a train turning back
at the end of its line, not a flicker. A train also names stations its line
passes without stopping, so an arrival at a station no trip of its route stops
at is left out. A line the GTFS version has no route for keeps all its
arrivals, since there is nothing to check them against.

Each arrival also carries the GTFS route of its line, ignoring case, and the
GTFS platform it named with that platform's parent station, each null where
the version has no match.
"""

from dataclasses import dataclass
from datetime import date

import duckdb
from lamp_schemas import TimeMethod

from .tables import (
    GTFS_RAIL_PLATFORMS,
    GTFS_RAIL_ROUTE_STATIONS,
    GTFS_RAIL_ROUTES,
    RAIL_STATION_ARRIVALS,
    RAIL_TRIP_PINGS,
)

# Pings further apart than this can't place an arrival between them.
GAP_LIMIT_SECONDS = 120


@dataclass(frozen=True)
class RailArrivalCounts:
    """How many arrivals the date's trips made, why some have no time, and what was left out.

    An arrival with more than one reason to have no time is counted under each.
    """

    arrivals: int
    timed: int
    too_far_apart: int
    flickered: int
    before_repeat_split: int
    flicker_repeats: int
    not_stopped_at: int


def build_rail_arrivals(connection: duckdb.DuckDBPyConnection, day: date) -> RailArrivalCounts:
    """Create the station arrival table from every trip's pings, and count the date's arrivals."""
    connection.execute(_CREATE_MARKED)
    left_out = _counts(connection, _COUNT_LEFT_OUT, day)
    connection.execute(_CREATE_ARRIVALS)
    connection.execute(f"DROP TABLE {_MARKED}")
    kept = _counts(connection, _COUNT_ARRIVALS, day)
    return RailArrivalCounts(
        arrivals=kept[0],
        timed=kept[1],
        too_far_apart=kept[2],
        flickered=kept[3],
        before_repeat_split=kept[4],
        flicker_repeats=left_out[0],
        not_stopped_at=left_out[1],
    )


def _counts(connection: duckdb.DuckDBPyConnection, query: str, day: date) -> tuple[int, ...]:
    row = connection.execute(query, [day]).fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no counts for {query}")
    return tuple(int(value) for value in row)


# Every query below is built from constants, with values passed as parameters,
# so nothing is injected.

_MARKED = "marked_rail_changes"

# Each change of a trip's next station, with whether its pings were close
# enough to time it, whether the trip's next change goes straight back,
# whether it is the change straight back, whether its route never stops at
# the station, and the GTFS route and platform it matches.
_CREATE_MARKED = f"""
CREATE TEMP TABLE {_MARKED} AS
WITH changes AS (
    SELECT *, date_diff('second', prdt_utc, next_prdt_utc) AS gap_seconds
    FROM {RAIL_TRIP_PINGS}
    WHERE next_station IS NOT NULL AND next_station <> "nextStaId"
),
with_returns AS (
    SELECT *,
        coalesce(
            lead(next_station) OVER trip_order = "nextStaId"
                AND lead(next_in_trip) OVER trip_order,
            false
        ) AS returns
    FROM changes
    WINDOW trip_order AS (PARTITION BY trip_key ORDER BY prdt_utc)
)
SELECT w.*,
    coalesce(lag(w.returns) OVER (PARTITION BY w.trip_key ORDER BY w.prdt_utc), false)
        AS flickered,
    r.route_id IS NOT NULL AND s.route_id IS NULL AS not_stopped_at,
    r.route_id AS gtfs_route_id,
    p.stop_id AS gtfs_stop_id,
    p.parent_station AS gtfs_parent_station
FROM with_returns w
LEFT JOIN {GTFS_RAIL_ROUTES} r ON lower(r.route_id) = lower(w.line)
LEFT JOIN {GTFS_RAIL_ROUTE_STATIONS} s
    ON s.route_id = r.route_id AND s.parent_station = w."nextStaId"
LEFT JOIN {GTFS_RAIL_PLATFORMS} p ON p.stop_id = w."nextStpId"
"""  # noqa: S608

_TIMED = f"gap_seconds <= {GAP_LIMIT_SECONDS} AND NOT flickered AND NOT before_repeat_split"

_CREATE_ARRIVALS = f"""
CREATE TABLE {RAIL_STATION_ARRIVALS} AS
SELECT
    service_date,
    trip_key,
    line,
    rn,
    row_number() OVER (PARTITION BY trip_key ORDER BY prdt_utc) AS arrival_seq,
    "nextStaId" AS station,
    "nextStpId" AS platform,
    gtfs_route_id AS route_id,
    gtfs_stop_id AS stop_id,
    gtfs_parent_station AS parent_station,
    prdt_utc AS last_before,
    next_prdt_utc AS first_after,
    gap_seconds,
    flickered,
    before_repeat_split,
    CASE WHEN {_TIMED} THEN prdt_utc + to_seconds(gap_seconds // 2) END AS arrival_dt,
    CASE WHEN {_TIMED} THEN '{TimeMethod.POLL_CHANGE}' END AS arrival_method
FROM {_MARKED}
WHERE NOT returns AND NOT not_stopped_at
ORDER BY trip_key, arrival_seq
"""  # noqa: S608

_COUNT_LEFT_OUT = f"""
SELECT count(*) FILTER (WHERE returns), count(*) FILTER (WHERE not_stopped_at AND NOT returns)
FROM {_MARKED}
WHERE service_date = ?
"""  # noqa: S608

_COUNT_ARRIVALS = f"""
SELECT count(*), count(arrival_dt),
    count(*) FILTER (WHERE gap_seconds > {GAP_LIMIT_SECONDS}), count(*) FILTER (WHERE flickered),
    count(*) FILTER (WHERE before_repeat_split)
FROM {RAIL_STATION_ARRIVALS}
WHERE service_date = ?
"""  # noqa: S608
