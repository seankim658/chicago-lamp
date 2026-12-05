"""A service date's train pings sorted into trips, one journey of one run each.

Train Tracker names a train by its line and run number, but a run number names
a train's work for part of a day, not one trip. So a run's pings, in the order
of their prdt, are cut into trips where the destination changes or more than
30 minutes pass between pings. A destination change from the Loop is not a
cut, since it comes in the Loop on the way home of a trip that the schedule
counts as one round trip. A change of direction alone is not a cut either,
since Train Tracker flips it on some lines with no change of destination.

A trip's service date is the Chicago date of its first ping, and its key names
its date, line, run and the UTC instant of that ping. Only the service date's
own trips are kept. Of other dates' trips, only when each ran is kept, as its
line, first and last ping and the next ping of its run, since headways must
know when another date's train could have been on the line. Each ping also
carries the next ping of its run, even one in the next trip, and whether that
ping is in the same trip, since a train reaches the last station of a trip
only as its next station moves on to the first of the next. A ping polled on
both sides of midnight is in both collection dates' files, so it is kept once,
as its first poll saw it. A ping without a line, run, prdt or next station
can't place a train, so it is left out.
"""

from dataclasses import dataclass
from datetime import date

import duckdb

from .tables import RAIL_OTHER_DATE_TRIPS, RAIL_PINGS, RAIL_TRIP_PINGS

# A wait longer than this between two pings of a run starts a new trip.
OUT_OF_SERVICE_MINUTES = 30
# The destination a train heading into the Loop shows, which changes in the
# Loop to the far end of its line partway round one trip.
LOOP_DESTINATION = "Loop"


@dataclass(frozen=True)
class RailTripPingCounts:
    """How many pings the date's trips hold, why other pings were left out, and why trips start.

    The causes count only cuts that start a trip of the date, and a cut with
    both causes is counted under each.
    """

    kept: int
    without_run: int
    other_dates: int
    trips: int
    destination_changes: int
    loop_changes: int
    out_of_service: int


def build_rail_trip_pings(connection: duckdb.DuckDBPyConnection, day: date) -> RailTripPingCounts:
    """Create the rail trip ping table for the service date, and count what went into it."""
    connection.execute(_CREATE_UNIQUE)
    without_run = _count(connection, _COUNT_WITHOUT_RUN)
    connection.execute(_CREATE_CUT)
    connection.execute(f"DROP TABLE {_UNIQUE}")
    causes = _causes(connection, day)
    other_dates = _count(connection, _COUNT_OTHER_DATES, [day])
    connection.execute(_CREATE_TRIP_PINGS, [day])
    connection.execute(_CREATE_OTHER_DATE_TRIPS, [day])
    connection.execute(f"DROP TABLE {_CUT}")
    return RailTripPingCounts(
        kept=_count(connection, _COUNT_KEPT),
        without_run=without_run,
        other_dates=other_dates,
        trips=_count(connection, _COUNT_TRIPS),
        destination_changes=causes[0],
        loop_changes=causes[1],
        out_of_service=causes[2],
    )


def _causes(connection: duckdb.DuckDBPyConnection, day: date) -> tuple[int, int, int]:
    row = connection.execute(_COUNT_CAUSES, [day]).fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no counts for {_COUNT_CAUSES}")
    destination_changes, loop_changes, out_of_service = row
    return destination_changes, loop_changes, out_of_service


def _count(
    connection: duckdb.DuckDBPyConnection, query: str, parameters: list[object] | None = None
) -> int:
    row = connection.execute(query, parameters).fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no count for {query}")
    count: int = row[0]
    return count


# Every query below is built from constants, with values passed as parameters,
# so nothing is injected.

_UNIQUE = "unique_rail_pings"
_CUT = "cut_rail_pings"
_RUN = "line, rn"
_TRIP_FIELDS = 'line, rn, prdt_utc, collection_date, "nextStaId", "nextStpId", "destNm"'

_CREATE_UNIQUE = f"""
CREATE TEMP TABLE {_UNIQUE} AS
SELECT {_TRIP_FIELDS} FROM {RAIL_PINGS}
QUALIFY row_number() OVER (PARTITION BY {_RUN}, prdt_utc ORDER BY poll_time_utc, raw_path) = 1
"""  # noqa: S608

_HAS_RUN = (
    "nullif(line, '') IS NOT NULL AND nullif(rn, '') IS NOT NULL AND prdt_utc IS NOT NULL "
    "AND nullif(\"nextStaId\", '') IS NOT NULL"
)

_COUNT_WITHOUT_RUN = f"SELECT count(*) FROM {_UNIQUE} WHERE NOT ({_HAS_RUN})"  # noqa: S608

# Each ping of a run, with why a trip starts at it, its trip's number within
# the run, the trip's first ping and the trip's service date.
_CREATE_CUT = f"""
CREATE TEMP TABLE {_CUT} AS
WITH with_previous AS (
    SELECT *,
        lag(prdt_utc) OVER run_order AS previous_time,
        lag("destNm") OVER run_order AS previous_destination
    FROM {_UNIQUE}
    WHERE {_HAS_RUN}
    WINDOW run_order AS (PARTITION BY {_RUN} ORDER BY prdt_utc)
),
with_causes AS (
    SELECT *,
        coalesce(
            date_diff('second', previous_time, prdt_utc) > {OUT_OF_SERVICE_MINUTES * 60}, false
        ) AS out_of_service,
        previous_time IS NOT NULL AND "destNm" IS DISTINCT FROM previous_destination
            AS destination_changed,
        coalesce(previous_destination = '{LOOP_DESTINATION}', false) AS from_loop
    FROM with_previous
),
numbered AS (
    SELECT *,
        previous_time IS NULL OR out_of_service OR (destination_changed AND NOT from_loop)
            AS starts_trip,
        sum(CASE WHEN previous_time IS NULL OR out_of_service
                OR (destination_changed AND NOT from_loop) THEN 1 ELSE 0 END)
            OVER (PARTITION BY {_RUN} ORDER BY prdt_utc) AS trip
    FROM with_causes
),
started AS (
    SELECT *,
        min(prdt_utc) OVER (PARTITION BY {_RUN}, trip) AS trip_start,
        lead(prdt_utc) OVER run_order AS next_prdt_utc,
        lead("nextStaId") OVER run_order AS next_station,
        lead(trip) OVER run_order = trip AS next_in_trip
    FROM numbered
    WINDOW run_order AS (PARTITION BY {_RUN} ORDER BY prdt_utc)
)
SELECT *, CAST(timezone('America/Chicago', trip_start) AS DATE) AS service_date FROM started
"""  # noqa: S608

_COUNT_CAUSES = f"""
SELECT count(*) FILTER (WHERE destination_changed AND NOT from_loop),
    count(*) FILTER (WHERE destination_changed AND from_loop),
    count(*) FILTER (WHERE out_of_service)
FROM {_CUT} WHERE service_date = ?
"""  # noqa: S608

_COUNT_OTHER_DATES = f"SELECT count(*) FROM {_CUT} WHERE service_date <> ?"  # noqa: S608

_CREATE_TRIP_PINGS = f"""
CREATE TABLE {RAIL_TRIP_PINGS} AS
SELECT
    service_date,
    service_date || ':' || line || ':' || rn || ':'
        || strftime(timezone('UTC', trip_start), '%Y%m%dT%H%M%SZ') AS trip_key,
    line,
    rn,
    trip_start,
    collection_date,
    prdt_utc,
    "nextStaId",
    "nextStpId",
    "destNm",
    next_prdt_utc,
    next_station,
    next_in_trip
FROM {_CUT}
WHERE service_date = ?
ORDER BY trip_key, prdt_utc
"""  # noqa: S608

_CREATE_OTHER_DATE_TRIPS = f"""
CREATE TABLE {RAIL_OTHER_DATE_TRIPS} AS
SELECT
    line,
    min(prdt_utc) AS first_ping,
    max(prdt_utc) AS last_ping,
    arg_max(next_prdt_utc, prdt_utc) AS next_ping
FROM {_CUT}
WHERE service_date <> ?
GROUP BY {_RUN}, trip
"""  # noqa: S608

_COUNT_KEPT = f"SELECT count(*) FROM {RAIL_TRIP_PINGS}"  # noqa: S608
_COUNT_TRIPS = f"SELECT count(DISTINCT trip_key) FROM {RAIL_TRIP_PINGS}"  # noqa: S608
