"""The pattern definition each trip segment ran on, and that definition's stops.

A segment uses the definition of its pattern first fetched on the collection
date of its first ping, or, when that date has none, the latest one fetched
before it. Every ping of a segment is measured against the same stops, even
when it runs past midnight into a date with a newer definition.

Compacted pattern files are read from the newest date back, and only until
every segment has its definition, so a date with fresh definitions reads only
its own files. A detour's pattern is used with its own points, as any other
pattern is, and its segments are marked as detoured. Each segment also takes
its definition's direction, which says whether a change of pattern began a new
journey. A stop without an ID or a distance can't be placed, so it is left out
and counted. Each stop keeps its position, where a bus at the stop would be.
"""

from dataclasses import dataclass
from datetime import date

import duckdb
from lamp_duck import quote
from lamp_schemas import BUS_PATTERN_TABLE

from .inputs import InputFiles
from .tables import BUS_PATTERN_STOPS, BUS_SEGMENT_PATTERNS, BUS_TRIP_PINGS


@dataclass(frozen=True)
class PatternCounts:
    """How many trip segments found their pattern's definition, and how far back that took."""

    segments: int
    without_definition: int
    stops_without_place: int
    dates_read: int


def find_segment_patterns(
    connection: duckdb.DuckDBPyConnection, files: InputFiles
) -> PatternCounts:
    """Create the segment pattern and pattern stop tables from the trip ping table."""
    connection.execute(_CREATE_SEGMENTS)
    connection.execute(_CREATE_POINTS)
    dates_read = _load_definitions(connection, files)
    connection.execute(_CREATE_SEGMENT_PATTERNS)
    stops_without_place = _count(connection, _COUNT_STOPS_WITHOUT_PLACE)
    connection.execute(_CREATE_PATTERN_STOPS)
    for table in (_SEGMENTS, _POINTS):
        connection.execute(f"DROP TABLE {table}")
    return PatternCounts(
        segments=_count(connection, _COUNT_SEGMENTS),
        without_definition=_count(connection, _COUNT_WITHOUT_DEFINITION),
        stops_without_place=stops_without_place,
        dates_read=dates_read,
    )


def _load_definitions(connection: duckdb.DuckDBPyConnection, files: InputFiles) -> int:
    """Load pattern files from the newest needed date back until every segment has one.

    Return how many dates were read.
    """
    newest = _newest_needed(connection)
    if newest is None:
        return 0
    dates = [day for day in files.compacted_dates(BUS_PATTERN_TABLE) if day <= newest]
    dates_read = 0
    for fetched_on in reversed(dates):
        if _count(connection, _COUNT_UNDEFINED) == 0:
            break
        _load_points(connection, files, fetched_on)
        dates_read += 1
    return dates_read


def _newest_needed(connection: duckdb.DuckDBPyConnection) -> date | None:
    # The table name is a constant, so nothing is injected.
    row = connection.execute(f"SELECT max(collection_date) FROM {_SEGMENTS}").fetchone()  # noqa: S608
    newest: date | None = None if row is None else row[0]
    return newest


def _load_points(
    connection: duckdb.DuckDBPyConnection, files: InputFiles, fetched_on: date
) -> None:
    """Add the date's definitions of the patterns segments use."""
    pattern_file = files.compacted(BUS_PATTERN_TABLE, fetched_on)
    connection.execute(_INSERT_POINTS.format(source=quote(str(pattern_file.path))), [fetched_on])
    pattern_file.path.unlink()


def _count(connection: duckdb.DuckDBPyConnection, query: str) -> int:
    row = connection.execute(query).fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no count for {query}")
    count: int = row[0]
    return count


# Every query below is built from constants, with values passed as parameters
# and paths as quoted literals, so nothing is injected.

_SEGMENTS = "bus_segments"
_POINTS = "bus_pattern_points"
_SEGMENT = "tatripid, vid, segment"

_CREATE_SEGMENTS = f"""
CREATE TEMP TABLE {_SEGMENTS} AS
SELECT {_SEGMENT}, any_value(pid) AS pid,
    arg_min(collection_date, tmstmp_utc) AS collection_date
FROM {BUS_TRIP_PINGS}
GROUP BY {_SEGMENT}
"""  # noqa: S608

_CREATE_POINTS = f"""
CREATE TEMP TABLE {_POINTS} (
    fetched_on DATE, pid BIGINT, rtdir VARCHAR, dtrid VARCHAR, point_list VARCHAR, seq BIGINT,
    typ VARCHAR, stpid VARCHAR, stpnm VARCHAR, pdist DOUBLE, lat DOUBLE, lon DOUBLE
)
"""

_INSERT_POINTS = (
    f"INSERT INTO {_POINTS} "  # noqa: S608
    "SELECT ?, pid, rtdir, dtrid, point_list, seq, typ, stpid, stpnm, pdist, lat, lon "
    "FROM read_parquet({source}) "
    f"WHERE pid IN (SELECT pid FROM {_SEGMENTS})"
)

# Each segment's definition, the newest fetched on or before its first ping's
# collection date.
_DEFINITIONS = f"""
SELECT s.tatripid, s.vid, s.segment, s.pid, max(p.fetched_on) AS fetched_on
FROM {_SEGMENTS} s
LEFT JOIN (SELECT DISTINCT pid, fetched_on FROM {_POINTS}) p
    ON p.pid = s.pid AND p.fetched_on <= s.collection_date
GROUP BY s.tatripid, s.vid, s.segment, s.pid
"""  # noqa: S608

_COUNT_UNDEFINED = f"SELECT count(*) FROM ({_DEFINITIONS}) WHERE fetched_on IS NULL"  # noqa: S608

_CREATE_SEGMENT_PATTERNS = f"""
CREATE TABLE {BUS_SEGMENT_PATTERNS} AS
SELECT d.tatripid, d.vid, d.segment, d.pid, d.fetched_on, any_value(p.rtdir) AS rtdir,
    coalesce(bool_or(p.dtrid IS NOT NULL), false) AS detoured
FROM ({_DEFINITIONS}) d
LEFT JOIN {_POINTS} p ON p.pid = d.pid AND p.fetched_on = d.fetched_on
GROUP BY d.tatripid, d.vid, d.segment, d.pid, d.fetched_on
ORDER BY d.tatripid, d.vid, d.segment
"""  # noqa: S608

# The stops of the definitions segments use.
_USED_STOPS = f"""
SELECT pid, fetched_on, seq, stpid, stpnm, pdist, lat, lon
FROM {_POINTS}
WHERE point_list = 'pt' AND typ = 'S'
    AND (pid, fetched_on) IN (SELECT DISTINCT pid, fetched_on FROM {BUS_SEGMENT_PATTERNS})
"""  # noqa: S608

_PLACED = "nullif(stpid, '') IS NOT NULL AND pdist IS NOT NULL"

_COUNT_STOPS_WITHOUT_PLACE = f"SELECT count(*) FROM ({_USED_STOPS}) WHERE NOT ({_PLACED})"  # noqa: S608

_CREATE_PATTERN_STOPS = f"""
CREATE TABLE {BUS_PATTERN_STOPS} AS
SELECT * FROM ({_USED_STOPS}) WHERE {_PLACED}
ORDER BY pid, fetched_on, seq
"""  # noqa: S608

_COUNT_SEGMENTS = f"SELECT count(*) FROM {BUS_SEGMENT_PATTERNS}"  # noqa: S608

_COUNT_WITHOUT_DEFINITION = f"SELECT count(*) FROM {BUS_SEGMENT_PATTERNS} WHERE fetched_on IS NULL"  # noqa: S608
