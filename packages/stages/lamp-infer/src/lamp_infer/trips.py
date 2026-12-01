"""A service date's bus pings sorted into trips, keeping only the pings stop crossings can use.

A trip is one vehicle running one trip of the schedule, named by tatripid, vid
and stsd, and its service date is its stsd. A ping polled on both sides of
midnight is in both collection dates' files, so it is kept once, as its first
poll saw it. A ping without a trip, a pattern or a distance can't place a
crossing, so it is left out.

Within a trip, a ping's distance is compared only with pings on the same
pattern, since each pattern measures distance from its own start, so a trip
that changes pattern starts a new segment. GPS error can put a bus behind where
it already was, and a ping behind the furthest point its segment has reached is
left out, so no stop is crossed twice. A ping at the same distance is kept,
since a bus standing at a stop reports the same distance more than once.
"""

from dataclasses import dataclass
from datetime import date

import duckdb

from .inputs import InvalidInputError
from .tables import BUS_PINGS, BUS_TRIP_PINGS

_STSD_FORMAT = "%Y-%m-%d"
_TRIP = "tatripid, vid"


@dataclass(frozen=True)
class TripPingCounts:
    """How many of the date's pings were kept, and why the others were not."""

    kept: int
    behind: int
    without_trip: int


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
    connection.execute(_CREATE_TRIP_PINGS)
    connection.execute(f"DROP TABLE {_RANKED}")
    return TripPingCounts(_count(connection, _COUNT_KEPT), behind, without_trip)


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
_TRIP_FIELDS = "vid, tmstmp_utc, collection_date, tatripid, stsd, stst, rt, pid, pdist, psgld"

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

# Each of the date's trip pings, with its segment and the furthest distance
# its segment reached before it.
_CREATE_RANKED = f"""
CREATE TEMP TABLE {_RANKED} AS
WITH on_date AS (
    SELECT * FROM {_UNIQUE} WHERE {_HAS_TRIP} AND stsd = ?
),
with_previous AS (
    SELECT *, lag(pid) OVER (PARTITION BY {_TRIP} ORDER BY tmstmp_utc) AS previous_pid
    FROM on_date
),
segmented AS (
    SELECT *, sum(CASE WHEN pid IS DISTINCT FROM previous_pid THEN 1 ELSE 0 END)
        OVER (PARTITION BY {_TRIP} ORDER BY tmstmp_utc) AS segment
    FROM with_previous
)
SELECT *, max(pdist) OVER (
    PARTITION BY {_TRIP}, segment ORDER BY tmstmp_utc
    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
) AS furthest_before
FROM segmented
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
    collection_date,
    tmstmp_utc,
    pdist,
    psgld
FROM {_RANKED}
WHERE furthest_before IS NULL OR pdist >= furthest_before
ORDER BY {_TRIP}, tmstmp_utc
"""  # noqa: S608

_COUNT_KEPT = f"SELECT count(*) FROM {BUS_TRIP_PINGS}"  # noqa: S608
