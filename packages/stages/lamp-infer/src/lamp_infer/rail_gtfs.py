"""The GTFS rail routes, platforms and stations a service date's rail events are matched to.

Train Tracker names a train's line as CTA's GTFS rail route ID in lower case,
and its next station and platform by their GTFS stop IDs. A platform is a stop
a rail trip of the version stops at whose parent station is set. A platform
takes the direction_id of the route's trips that stop at it, and none when
trips in both directions do, since a platform both ways use says nothing of a
train's direction. A route's stations are the parent stations its trips stop
at, so a station a train names that none of them stop at can be told apart.
CTA names the directions of some lines, such as North, and gives the rest a
bare number, which is not a name and is left out. A date with no GTFS version
matches nothing.
"""

from dataclasses import dataclass
from pathlib import Path

import duckdb
from lamp_duck import quote

from .gtfs_ids import check_direction_ids
from .inputs import InputFiles
from .tables import (
    GTFS_RAIL_DIRECTIONS,
    GTFS_RAIL_PLATFORM_DIRECTIONS,
    GTFS_RAIL_PLATFORMS,
    GTFS_RAIL_ROUTE_STATIONS,
    GTFS_RAIL_ROUTES,
)

# GTFS's route_type for a subway or elevated train.
RAIL_ROUTE_TYPE = "1"


@dataclass(frozen=True)
class RailGtfsCounts:
    """How many rail IDs the date's GTFS version offers to match.

    A platform that trips in both directions of its route stop at is two-way
    and has no direction.
    """

    routes: int
    platforms: int
    one_way_platforms: int
    two_way_platforms: int
    route_stations: int


def load_rail_gtfs_ids(
    connection: duckdb.DuckDBPyConnection, files: InputFiles, version: str | None
) -> RailGtfsCounts:
    """Create the GTFS rail tables, empty when the date has no version."""
    _create_empty_tables(connection)
    if version is None:
        return RailGtfsCounts(0, 0, 0, 0, 0)
    routes = files.gtfs_table(version, "routes", ("route_id", "route_type"))
    _insert(connection, _INSERT_ROUTES, routes)
    trips = files.gtfs_table(version, "trips", ("route_id", "trip_id", "direction_id", "direction"))
    check_direction_ids(connection, version, trips)
    _insert(connection, _INSERT_TRIPS, trips)
    stop_times = files.gtfs_table(version, "stop_times", ("trip_id", "stop_id"))
    _insert(connection, _INSERT_STOP_TIMES, stop_times)
    stops = files.gtfs_table(version, "stops", ("stop_id", "parent_station"))
    _insert(connection, _INSERT_PLATFORMS, stops)
    for query in _DERIVED:
        connection.execute(query)
    counts = RailGtfsCounts(*(_count(connection, query) for query in _COUNTS))
    for table in (_RAIL_TRIPS, _RAIL_STOP_TIMES, _TWO_WAY):
        connection.execute(f"DROP TABLE {table}")
    return counts


def _create_empty_tables(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute(f"CREATE TABLE {GTFS_RAIL_ROUTES} (route_id VARCHAR)")
    connection.execute(
        f"CREATE TABLE {GTFS_RAIL_PLATFORMS} (stop_id VARCHAR, parent_station VARCHAR)"
    )
    connection.execute(
        f"CREATE TABLE {GTFS_RAIL_PLATFORM_DIRECTIONS} "
        "(route_id VARCHAR, stop_id VARCHAR, direction_id INTEGER)"
    )
    connection.execute(
        f"CREATE TABLE {GTFS_RAIL_DIRECTIONS} "
        "(route_id VARCHAR, direction_id INTEGER, direction VARCHAR)"
    )
    connection.execute(
        f"CREATE TABLE {GTFS_RAIL_ROUTE_STATIONS} (route_id VARCHAR, parent_station VARCHAR)"
    )
    connection.execute(
        f"CREATE TEMP TABLE {_RAIL_TRIPS} "
        "(route_id VARCHAR, trip_id VARCHAR, direction_id VARCHAR, direction VARCHAR)"
    )
    connection.execute(f"CREATE TEMP TABLE {_RAIL_STOP_TIMES} (trip_id VARCHAR, stop_id VARCHAR)")
    connection.execute(f"CREATE TEMP TABLE {_TWO_WAY} (route_id VARCHAR, stop_id VARCHAR)")


def _insert(connection: duckdb.DuckDBPyConnection, query: str, path: Path) -> None:
    connection.execute(query.format(source=quote(str(path))))
    path.unlink()


def _count(connection: duckdb.DuckDBPyConnection, query: str) -> int:
    row = connection.execute(query).fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no count for {query}")
    count: int = row[0]
    return count


# Every query below is built from constants, and each source is a quoted
# literal, so nothing is injected.

# The version's rail trips, and the stops of each.
_RAIL_TRIPS = "gtfs_rail_trips"
_RAIL_STOP_TIMES = "gtfs_rail_stop_times"
# Each route's platforms that trips in both directions stop at.
_TWO_WAY = "gtfs_rail_two_way_platforms"

_INSERT_ROUTES = (
    f"INSERT INTO {GTFS_RAIL_ROUTES} "  # noqa: S608
    "SELECT DISTINCT route_id FROM read_parquet({source}) "
    f"WHERE route_id IS NOT NULL AND route_type = '{RAIL_ROUTE_TYPE}'"
)

_INSERT_TRIPS = (
    f"INSERT INTO {_RAIL_TRIPS} "  # noqa: S608
    "SELECT route_id, trip_id, direction_id, direction FROM read_parquet({source}) "
    f"WHERE route_id IN (SELECT route_id FROM {GTFS_RAIL_ROUTES}) AND trip_id IS NOT NULL"
)

_INSERT_STOP_TIMES = (
    f"INSERT INTO {_RAIL_STOP_TIMES} "  # noqa: S608
    "SELECT DISTINCT trip_id, stop_id FROM read_parquet({source}) "
    f"WHERE trip_id IN (SELECT trip_id FROM {_RAIL_TRIPS}) AND stop_id IS NOT NULL"
)

_INSERT_PLATFORMS = (
    f"INSERT INTO {GTFS_RAIL_PLATFORMS} "  # noqa: S608
    "SELECT DISTINCT stop_id, parent_station FROM read_parquet({source}) "
    f"WHERE stop_id IN (SELECT stop_id FROM {_RAIL_STOP_TIMES}) "
    "AND coalesce(parent_station, '') <> ''"
)

# Each route's platforms with the direction_ids of the trips that stop there,
# split into those with one direction and those with both. A trip with no
# direction_id says nothing of its platforms' direction.
_DIRECTIONS = f"""
SELECT t.route_id, st.stop_id, list(DISTINCT t.direction_id) AS direction_ids
FROM {_RAIL_STOP_TIMES} st
JOIN {_RAIL_TRIPS} t USING (trip_id)
WHERE st.stop_id IN (SELECT stop_id FROM {GTFS_RAIL_PLATFORMS}) AND t.direction_id IS NOT NULL
GROUP BY t.route_id, st.stop_id
"""  # noqa: S608

_DERIVED = (
    f"""
    INSERT INTO {GTFS_RAIL_PLATFORM_DIRECTIONS}
    SELECT route_id, stop_id, CAST(direction_ids[1] AS INTEGER)
    FROM ({_DIRECTIONS}) WHERE len(direction_ids) = 1
    """,  # noqa: S608
    f"""
    INSERT INTO {_TWO_WAY}
    SELECT route_id, stop_id FROM ({_DIRECTIONS}) WHERE len(direction_ids) > 1
    """,  # noqa: S608
    f"""
    INSERT INTO {GTFS_RAIL_DIRECTIONS}
    SELECT route_id, CAST(direction_id AS INTEGER), any_value(direction)
    FROM {_RAIL_TRIPS}
    WHERE direction_id IS NOT NULL AND NOT regexp_full_match(direction, '[0-9]*')
    GROUP BY route_id, direction_id
    HAVING count(DISTINCT direction) = 1
    """,  # noqa: S608
    f"""
    INSERT INTO {GTFS_RAIL_ROUTE_STATIONS}
    SELECT DISTINCT t.route_id, p.parent_station
    FROM {_RAIL_STOP_TIMES} st
    JOIN {_RAIL_TRIPS} t USING (trip_id)
    JOIN {GTFS_RAIL_PLATFORMS} p USING (stop_id)
    """,  # noqa: S608
)

# In the order of RailGtfsCounts's fields.
_COUNTS = (
    f"SELECT count(*) FROM {GTFS_RAIL_ROUTES}",  # noqa: S608
    f"SELECT count(*) FROM {GTFS_RAIL_PLATFORMS}",  # noqa: S608
    f"SELECT count(*) FROM {GTFS_RAIL_PLATFORM_DIRECTIONS}",  # noqa: S608
    f"SELECT count(*) FROM {_TWO_WAY}",  # noqa: S608
    f"SELECT count(*) FROM {GTFS_RAIL_ROUTE_STATIONS}",  # noqa: S608
)
