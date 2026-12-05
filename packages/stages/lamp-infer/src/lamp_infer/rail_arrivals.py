"""When each rail trip reached each station, from the changes of its next station.

Train Tracker names the station a train is heading for. That name moves on to
the following station as the train reaches it, so each change of a run's next
station is an arrival at the station it named before. The arrival belongs to
the trip of the ping before the change, and its platform is the one that ping
named. Its time is the midpoint between the prdt of that ping and of the next,
to the whole second, as prdt is, since the train arrived somewhere between
them. When the two pings are too far apart, the train arrived at a time they
can't tell, so the time is null. A run's last ping names a station it was
never seen to reach, so it gives no arrival.
"""

from dataclasses import dataclass

import duckdb
from lamp_schemas import TimeMethod

from .tables import RAIL_STATION_ARRIVALS, RAIL_TRIP_PINGS

# Pings further apart than this can't place an arrival between them.
GAP_LIMIT_SECONDS = 120


@dataclass(frozen=True)
class RailArrivalCounts:
    """How many arrivals the date's trips made, and how many of them could be timed."""

    arrivals: int
    timed: int
    too_far_apart: int


def build_rail_arrivals(connection: duckdb.DuckDBPyConnection) -> RailArrivalCounts:
    """Create the station arrival table from the trip pings, and count its arrivals."""
    connection.execute(_CREATE_ARRIVALS)
    row = connection.execute(_COUNT_ARRIVALS).fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no counts for {_COUNT_ARRIVALS}")
    arrivals, timed, too_far_apart = row
    return RailArrivalCounts(arrivals, timed, too_far_apart)


# Every query below is built from constants, so nothing is injected.

_GAP = "date_diff('second', prdt_utc, next_prdt_utc)"

_CREATE_ARRIVALS = f"""
CREATE TABLE {RAIL_STATION_ARRIVALS} AS
WITH changes AS (
    SELECT *, {_GAP} <= {GAP_LIMIT_SECONDS} AS timed
    FROM {RAIL_TRIP_PINGS}
    WHERE next_station IS NOT NULL AND next_station <> "nextStaId"
)
SELECT
    service_date,
    trip_key,
    line,
    rn,
    row_number() OVER (PARTITION BY trip_key ORDER BY prdt_utc) AS arrival_seq,
    "nextStaId" AS station,
    "nextStpId" AS platform,
    prdt_utc AS last_before,
    next_prdt_utc AS first_after,
    CASE WHEN timed THEN prdt_utc + to_seconds({_GAP} // 2) END AS arrival_dt,
    CASE WHEN timed THEN '{TimeMethod.POLL_CHANGE}' END AS arrival_method
FROM changes
ORDER BY trip_key, arrival_seq
"""  # noqa: S608

_COUNT_ARRIVALS = f"""
SELECT count(*), count(arrival_dt), count(*) FILTER (WHERE arrival_dt IS NULL)
FROM {RAIL_STATION_ARRIVALS}
"""  # noqa: S608
