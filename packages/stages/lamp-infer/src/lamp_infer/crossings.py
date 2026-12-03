"""When each trip segment arrived at and left each stop it passed.

A segment passed a stop when the stop's distance lies between the segment's
first and last ping. A ping within the stop radius of a stop of its pattern is
at the nearest one, or the earlier of two equally near, so two stops closer
together than twice the radius never share a ping. When two or more of a
segment's pings are at a stop, the bus was seen there: arrival is the first of
them and departure the last, and dwell is the time between. Since a segment's
pings never go back along its pattern, each stop's pings then come after the
previous stop's. Otherwise the stop's crossing is worked out between the last
ping short of the stop and the next ping, which is at or past it, in proportion
to distance. That time is both arrival and departure, to the whole second, as
pings are, and dwell is unknown. When those two pings are too far apart in
time, or no ping lies short of the stop, the bus passed the stop at a time the
pings can't tell, so the times are null. They are null too when the bus would
have moved between the two pings faster than a bus goes, since such a step is
a jump in the reported position, not travel. Each crossing keeps its segment's
route, pattern, direction and detour mark. A segment ends where its route
changes, so its route is that of its first ping.
"""

from dataclasses import dataclass

import duckdb
from lamp_schemas import TimeMethod

from .tables import BUS_PATTERN_STOPS, BUS_SEGMENT_PATTERNS, BUS_STOP_CROSSINGS, BUS_TRIP_PINGS

# Pings further apart than this can't place a crossing between them.
GAP_LIMIT_SECONDS = 120
# 60 miles an hour. A step faster than this is a jump in the reported position.
SPEED_LIMIT_FEET_PER_SECOND = 88
# About a bus length plus GPS error, so a ping this close is at the stop.
STOP_RADIUS_FEET = 100


@dataclass(frozen=True)
class CrossingCounts:
    """How many stops trips passed, and how each one's times were found."""

    stops: int
    observed: int
    interpolated: int
    too_far_apart: int
    too_fast: int
    unbracketed: int


def build_stop_crossings(connection: duckdb.DuckDBPyConnection) -> CrossingCounts:
    """Create the stop crossing table from the trip, segment and pattern stop tables."""
    connection.execute(_CREATE_PASSED)
    connection.execute(_CREATE_CROSSINGS)
    connection.execute(f"DROP TABLE {_PASSED}")
    row = connection.execute(_COUNT).fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no counts of stop crossings")
    return CrossingCounts(*row)


# Every query below is built from constants, so nothing is injected.

_PASSED = "bus_passed_stops"
_SEGMENT = "tatripid, vid, segment"
_SAME_SEGMENT = "s.tatripid = p.tatripid AND s.vid = p.vid AND s.segment = p.segment"

# Each stop a segment passed, with its pattern's definition.
_CREATE_PASSED = f"""
CREATE TEMP TABLE {_PASSED} AS
WITH ranges AS (
    SELECT {_SEGMENT}, min(pdist) AS first_pdist, max(pdist) AS last_pdist,
        arg_min(rt, tmstmp_utc) AS rt
    FROM {BUS_TRIP_PINGS}
    GROUP BY {_SEGMENT}
)
SELECT sp.tatripid, sp.vid, sp.segment, r.rt, sp.pid, sp.fetched_on, sp.rtdir, sp.detoured,
    st.seq AS stop_seq, st.stpid, st.stpnm, st.pdist AS stop_pdist
FROM {BUS_SEGMENT_PATTERNS} sp
JOIN ranges r USING ({_SEGMENT})
JOIN {BUS_PATTERN_STOPS} st ON st.pid = sp.pid AND st.fetched_on = sp.fetched_on
WHERE st.pdist BETWEEN r.first_pdist AND r.last_pdist
"""  # noqa: S608

# Each ping within the stop radius of a stop of its segment's pattern, with the
# nearest such stop, or the earlier of two equally near.
_AT_STOP = f"""
SELECT p.tatripid, p.vid, p.segment, p.tmstmp_utc, st.seq AS stop_seq
FROM {BUS_TRIP_PINGS} p
JOIN {BUS_SEGMENT_PATTERNS} sp USING ({_SEGMENT})
JOIN {BUS_PATTERN_STOPS} st
    ON st.pid = sp.pid AND st.fetched_on = sp.fetched_on
    AND p.pdist BETWEEN st.pdist - {STOP_RADIUS_FEET} AND st.pdist + {STOP_RADIUS_FEET}
QUALIFY row_number() OVER (
    PARTITION BY p.tatripid, p.vid, p.segment, p.tmstmp_utc
    ORDER BY abs(p.pdist - st.pdist), st.seq
) = 1
"""  # noqa: S608

# How many of each segment's pings were at each stop, and the first and last.
_NEAR = f"""
SELECT {_SEGMENT}, stop_seq, count(*) AS pings,
    min(tmstmp_utc) AS first_near, max(tmstmp_utc) AS last_near
FROM ({_AT_STOP})
GROUP BY {_SEGMENT}, stop_seq
"""  # noqa: S608

# Each step a segment moved forward between two pings. A bus standing still
# crosses nothing, so only forward steps are kept, and their starting
# distances then rise strictly within a segment.
_FORWARD_STEPS = f"""
SELECT * FROM (
    SELECT {_SEGMENT},
        CAST(pdist AS DOUBLE) AS from_pdist, tmstmp_utc AS from_time,
        lead(pdist) OVER segment_order AS to_pdist,
        lead(tmstmp_utc) OVER segment_order AS to_time
    FROM {BUS_TRIP_PINGS}
    WINDOW segment_order AS (PARTITION BY {_SEGMENT} ORDER BY tmstmp_utc)
)
WHERE to_pdist > from_pdist
"""  # noqa: S608

# Each stop with the forward step that starts nearest short of it, if any.
_BRACKETED = f"""
SELECT s.*, p.from_pdist, p.from_time, p.to_pdist, p.to_time
FROM {_PASSED} s
ASOF LEFT JOIN ({_FORWARD_STEPS}) p
    ON {_SAME_SEGMENT} AND s.stop_pdist > p.from_pdist
"""  # noqa: S608

_OBSERVED = "n.pings >= 2"
_BRACKETS = "b.from_time IS NOT NULL AND b.stop_pdist <= b.to_pdist"
_WITHIN_GAP = f"date_diff('second', b.from_time, b.to_time) <= {GAP_LIMIT_SECONDS}"
_WITHIN_SPEED = (
    "(b.to_pdist - b.from_pdist) * 1000000 "
    f"<= {SPEED_LIMIT_FEET_PER_SECOND} * date_diff('microsecond', b.from_time, b.to_time)"
)
_UNSEEN = f"NOT coalesce({_OBSERVED}, false) AND {_BRACKETS}"
_INTERPOLATED = f"{_UNSEEN} AND {_WITHIN_GAP} AND {_WITHIN_SPEED}"
_CROSSING = (
    "b.from_time + to_seconds(round("
    "date_diff('microsecond', b.from_time, b.to_time) / 1000000.0 "
    "* (b.stop_pdist - b.from_pdist) / (b.to_pdist - b.from_pdist)))"
)

_CREATE_CROSSINGS = f"""
CREATE TABLE {BUS_STOP_CROSSINGS} AS
WITH timed AS (
    SELECT b.tatripid, b.vid, b.segment, b.rt, b.pid, b.fetched_on, b.rtdir, b.detoured,
        b.stop_seq, b.stpid, b.stpnm, b.stop_pdist,
        CASE WHEN {_OBSERVED} THEN n.first_near WHEN {_INTERPOLATED} THEN {_CROSSING}
            END AS arrival_dt,
        CASE WHEN {_OBSERVED} THEN n.last_near WHEN {_INTERPOLATED} THEN {_CROSSING}
            END AS departure_dt,
        CASE WHEN {_OBSERVED} THEN '{TimeMethod.OBSERVED}'
            WHEN {_INTERPOLATED} THEN '{TimeMethod.INTERPOLATED}' END AS method,
        CASE WHEN {_OBSERVED} THEN date_diff('second', n.first_near, n.last_near)
            END AS dwell_time_seconds,
        coalesce({_UNSEEN} AND NOT {_WITHIN_GAP}, false) AS too_far_apart,
        coalesce({_UNSEEN} AND {_WITHIN_GAP} AND NOT {_WITHIN_SPEED}, false) AS too_fast
    FROM ({_BRACKETED}) b
    LEFT JOIN ({_NEAR}) n USING (tatripid, vid, segment, stop_seq)
)
SELECT tatripid, vid, segment, rt, pid, fetched_on, rtdir, detoured,
    stop_seq, stpid, stpnm, stop_pdist,
    arrival_dt, method AS arrival_method, departure_dt, method AS departure_method,
    dwell_time_seconds, too_far_apart, too_fast
FROM timed
ORDER BY tatripid, vid, segment, stop_seq
"""  # noqa: S608

_COUNT = f"""
SELECT count(*),
    count(*) FILTER (WHERE arrival_method = '{TimeMethod.OBSERVED}'),
    count(*) FILTER (WHERE arrival_method = '{TimeMethod.INTERPOLATED}'),
    count(*) FILTER (WHERE too_far_apart),
    count(*) FILTER (WHERE too_fast),
    count(*) FILTER (WHERE arrival_method IS NULL AND NOT too_far_apart AND NOT too_fast)
FROM {BUS_STOP_CROSSINGS}
"""  # noqa: S608
