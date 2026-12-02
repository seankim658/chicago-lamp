"""Each trip segment's journey, one bus's single pass along its route.

A segment continues the journey before it only when it changes pattern and
keeps its direction, as a bus going onto or off a detour does. Every other cut,
and a change of direction, starts a new journey. A segment whose direction is
unknown, or follows one whose direction is unknown, starts a new journey, since
two journeys must not be joined without knowing they are one. A journey is
named by the instant of its first ping, so a change to where one journey ends
leaves the names of the trip's other journeys alone.
"""

from dataclasses import dataclass

import duckdb

from .tables import BUS_SEGMENT_JOURNEYS, BUS_SEGMENT_PATTERNS, BUS_TRIP_PINGS


@dataclass(frozen=True)
class JourneyCounts:
    """How many journeys the date's trips made, and how many began at a change of pattern.

    A change of pattern begins a journey when it changes direction, or when the
    direction on either side of it is unknown.
    """

    journeys: int
    direction_changes: int
    unknown_directions: int


def build_segment_journeys(connection: duckdb.DuckDBPyConnection) -> JourneyCounts:
    """Create the segment journey table from the trip ping and segment pattern tables."""
    connection.execute(_CREATE_STARTS)
    row = connection.execute(_COUNT_STARTS).fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no counts for {_COUNT_STARTS}")
    direction_changes, unknown_directions = row
    connection.execute(_CREATE_SEGMENT_JOURNEYS)
    connection.execute(f"DROP TABLE {_STARTS}")
    return JourneyCounts(
        journeys=_count_journeys(connection),
        direction_changes=direction_changes,
        unknown_directions=unknown_directions,
    )


def _count_journeys(connection: duckdb.DuckDBPyConnection) -> int:
    row = connection.execute(_COUNT_JOURNEYS).fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no count for {_COUNT_JOURNEYS}")
    journeys: int = row[0]
    return journeys


# Every query below is built from constants, so nothing is injected.

_TRIP = "tatripid, vid"
_STARTS = "bus_segment_starts"

# Each segment with its first ping, whether a cut at it starts a journey, and its
# direction beside the previous segment's.
_SEGMENTS = f"""
SELECT p.tatripid, p.vid, p.segment, p.cut, p.first_ping, s.rtdir,
    lag(s.rtdir) OVER trip_order AS previous_rtdir,
    lag(p.segment) OVER trip_order IS NULL AS first_segment
FROM (
    SELECT {_TRIP}, segment, bool_or(starts_journey) AS cut, min(tmstmp_utc) AS first_ping
    FROM {BUS_TRIP_PINGS}
    GROUP BY {_TRIP}, segment
) p
JOIN {BUS_SEGMENT_PATTERNS} s USING ({_TRIP}, segment)
WINDOW trip_order AS (PARTITION BY p.tatripid, p.vid ORDER BY p.segment)
"""  # noqa: S608

# Why each segment that changes pattern without another cut does or doesn't
# start a journey.
_CREATE_STARTS = f"""
CREATE TEMP TABLE {_STARTS} AS
SELECT *,
    pattern_change AND rtdir IS NOT NULL AND previous_rtdir IS NOT NULL
        AND rtdir <> previous_rtdir AS turned,
    pattern_change AND (rtdir IS NULL OR previous_rtdir IS NULL) AS direction_unknown
FROM (SELECT *, NOT first_segment AND NOT cut AS pattern_change FROM ({_SEGMENTS}))
"""  # noqa: S608

_COUNT_STARTS = f"""
SELECT count(*) FILTER (WHERE turned), count(*) FILTER (WHERE direction_unknown)
FROM {_STARTS}
"""  # noqa: S608

_CREATE_SEGMENT_JOURNEYS = f"""
CREATE TABLE {BUS_SEGMENT_JOURNEYS} AS
WITH numbered AS (
    SELECT *, sum(CASE WHEN first_segment OR cut OR turned OR direction_unknown THEN 1 ELSE 0 END)
        OVER (PARTITION BY {_TRIP} ORDER BY segment) AS journey_number
    FROM {_STARTS}
)
SELECT {_TRIP}, segment,
    min(first_ping) OVER (PARTITION BY {_TRIP}, journey_number) AS journey_start
FROM numbered
ORDER BY {_TRIP}, segment
"""  # noqa: S608

_COUNT_JOURNEYS = f"SELECT count(DISTINCT ({_TRIP}, journey_start)) FROM {BUS_SEGMENT_JOURNEYS}"  # noqa: S608
