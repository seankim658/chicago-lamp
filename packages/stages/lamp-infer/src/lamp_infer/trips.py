"""A service date's bus pings sorted into trip segments, keeping only the pings crossings can use.

Bus Tracker names a bus's trip by tatripid, vid and stsd, and the trip's
service date is its stsd. A ping polled on both sides of midnight is in both
collection dates' files, so it is kept once, as its first poll saw it. A ping
without a trip, a pattern or a distance can't place a crossing, so it is left
out.

A trip is cut into segments, each on one pattern, since each pattern measures
distance from its own start. A segment ends when the bus changes pattern or
route, waits more than 30 minutes between pings, or restarts its pattern. Bus
Tracker can keep one tatripid on a bus for many journeys along a route, so a
long wait or a restart means a new journey, as a route change does. A restart
is a fall of more than 2,500 feet from the bus's previous ping on the same
pattern, unless the bus's next ping comes within 120 seconds and is back at or
past where the fall began, since a bus can't drive that far back so soon and
such a ping is a GPS error. Each segment's first ping says whether the segment
starts a new journey, which every cut but a pattern change does. A pattern
change starts a new journey only when it changes direction, which is known
once the segment's pattern definition is found.

Each ping keeps the position it reported, as numbers. Bus Tracker sends
latitude and longitude as text, and text that isn't a number gives no
position, since a bus with no readable position can't be placed at a stop.

GPS error can also put a bus a little behind where it already was, and a ping
behind the furthest point its segment has reached is left out, so no stop is
crossed twice. A ping at the same distance is kept, since a bus standing at a
stop reports the same distance more than once.
"""

from dataclasses import dataclass
from datetime import date

import duckdb

from .inputs import InvalidInputError
from .tables import BUS_PINGS, BUS_TRIP_PINGS

# A wait longer than this between two pings means the bus left service.
OUT_OF_SERVICE_MINUTES = 30
# A fall back along a pattern longer than this means the bus started it again.
RESTART_FEET = 2500
# A bus back past where it fell from within this time never left, so its fall was a GPS error.
GLITCH_SECONDS = 120

_STSD_FORMAT = "%Y-%m-%d"
_TRIP = "tatripid, vid"


@dataclass(frozen=True)
class TripPingCounts:
    """How many of the date's pings were kept, why the others were not, and why segments split.

    A segment start with more than one cause is counted under each.
    """

    kept: int
    behind: int
    without_trip: int
    route_changes: int
    out_of_service: int
    restarts: int


def build_trip_pings(connection: duckdb.DuckDBPyConnection, day: date) -> TripPingCounts:
    """Create the trip ping table for the service date, and count what went into it.

    Raise InvalidInputError when a ping's stsd is not a date, since that
    means CTA changed the feed and no ping's service date could be trusted.
    """
    _check_stsd(connection)
    connection.execute(_CREATE_UNIQUE)
    without_trip = _count(connection, _COUNT_WITHOUT_TRIP)
    connection.execute(_CREATE_RANKED, [day.isoformat()])
    connection.execute(f"DROP TABLE {_UNIQUE}")
    behind = _count(connection, _COUNT_BEHIND)
    route_changes, out_of_service, restarts = _cuts(connection)
    connection.execute(_CREATE_TRIP_PINGS)
    connection.execute(f"DROP TABLE {_RANKED}")
    return TripPingCounts(
        kept=_count(connection, _COUNT_KEPT),
        behind=behind,
        without_trip=without_trip,
        route_changes=route_changes,
        out_of_service=out_of_service,
        restarts=restarts,
    )


def _cuts(connection: duckdb.DuckDBPyConnection) -> tuple[int, int, int]:
    row = connection.execute(_COUNT_CUTS).fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no counts for {_COUNT_CUTS}")
    route_changes, out_of_service, restarts = row
    return route_changes, out_of_service, restarts


def _check_stsd(connection: duckdb.DuckDBPyConnection) -> None:
    # The view name and format are constants, so nothing is injected.
    query = (
        f"SELECT stsd FROM {BUS_PINGS} WHERE stsd IS NOT NULL "  # noqa: S608
        f"AND strftime(try_strptime(stsd, '{_STSD_FORMAT}'), '{_STSD_FORMAT}') "
        "IS DISTINCT FROM stsd LIMIT 1"
    )
    row = connection.execute(query).fetchone()
    if row is not None:
        raise InvalidInputError(f"bus ping stsd must look like {_STSD_FORMAT}, got {row[0]!r}")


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

_UNIQUE = "unique_bus_pings"
_RANKED = "ranked_bus_pings"
# The fields trips need.
_TRIP_FIELDS = (
    "vid, tmstmp_utc, collection_date, tatripid, stsd, stst, rt, pid, pdist, psgld, lat, lon"
)

_CREATE_UNIQUE = f"""
CREATE TEMP TABLE {_UNIQUE} AS
SELECT {_TRIP_FIELDS} FROM {BUS_PINGS}
QUALIFY row_number() OVER (PARTITION BY vid, tmstmp_utc ORDER BY poll_time_utc, raw_path) = 1
"""  # noqa: S608

_HAS_TRIP = (
    "nullif(tatripid, '') IS NOT NULL AND vid IS NOT NULL AND stsd IS NOT NULL "
    "AND pid IS NOT NULL AND pdist IS NOT NULL AND tmstmp_utc IS NOT NULL"
)

_COUNT_WITHOUT_TRIP = f"SELECT count(*) FROM {_UNIQUE} WHERE NOT ({_HAS_TRIP})"  # noqa: S608

# Each of the date's trip pings, with why a segment starts at it, its segment
# and the furthest distance its segment reached before it.
_CREATE_RANKED = f"""
CREATE TEMP TABLE {_RANKED} AS
WITH on_date AS (
    SELECT * FROM {_UNIQUE} WHERE {_HAS_TRIP} AND stsd = ?
),
with_neighbours AS (
    SELECT *,
        lag(pid) OVER trip_order AS previous_pid,
        lag(rt) OVER trip_order AS previous_rt,
        lag(tmstmp_utc) OVER trip_order AS previous_time,
        lag(pdist) OVER (PARTITION BY {_TRIP}, pid ORDER BY tmstmp_utc) AS previous_on_pattern,
        lead(pid) OVER trip_order AS next_pid,
        lead(pdist) OVER trip_order AS next_pdist,
        lead(tmstmp_utc) OVER trip_order AS next_time
    FROM on_date
    WINDOW trip_order AS (PARTITION BY {_TRIP} ORDER BY tmstmp_utc)
),
with_causes AS (
    SELECT *,
        coalesce(rt <> previous_rt, false) AS route_changed,
        coalesce(
            date_diff('second', previous_time, tmstmp_utc) > {OUT_OF_SERVICE_MINUTES * 60}, false
        ) AS out_of_service,
        coalesce(previous_on_pattern - pdist > {RESTART_FEET}, false)
            AND NOT coalesce(
                next_pid = pid AND next_pdist >= previous_on_pattern
                    AND date_diff('second', tmstmp_utc, next_time) <= {GLITCH_SECONDS},
                false
            ) AS restarted
    FROM with_neighbours
),
segmented AS (
    SELECT *,
        previous_time IS NULL OR route_changed OR out_of_service OR restarted AS starts_journey,
        sum(CASE WHEN pid IS DISTINCT FROM previous_pid OR route_changed OR out_of_service
            OR restarted THEN 1 ELSE 0 END) OVER (PARTITION BY {_TRIP} ORDER BY tmstmp_utc)
            AS segment
    FROM with_causes
)
SELECT *, max(pdist) OVER (
    PARTITION BY {_TRIP}, segment ORDER BY tmstmp_utc
    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
) AS furthest_before
FROM segmented
"""  # noqa: S608

_COUNT_CUTS = f"""
SELECT count(*) FILTER (WHERE route_changed), count(*) FILTER (WHERE out_of_service),
    count(*) FILTER (WHERE restarted)
FROM {_RANKED}
"""  # noqa: S608

_COUNT_BEHIND = f"SELECT count(*) FROM {_RANKED} WHERE pdist < furthest_before"  # noqa: S608

_CREATE_TRIP_PINGS = f"""
CREATE TABLE {BUS_TRIP_PINGS} AS
SELECT
    CAST(stsd AS DATE) AS service_date,
    tatripid,
    vid,
    stst,
    rt,
    pid,
    segment,
    starts_journey,
    collection_date,
    tmstmp_utc,
    pdist,
    psgld,
    try_cast(lat AS DOUBLE) AS lat,
    try_cast(lon AS DOUBLE) AS lon
FROM {_RANKED}
WHERE furthest_before IS NULL OR pdist >= furthest_before
ORDER BY {_TRIP}, tmstmp_utc
"""  # noqa: S608

_COUNT_KEPT = f"SELECT count(*) FROM {BUS_TRIP_PINGS}"  # noqa: S608
