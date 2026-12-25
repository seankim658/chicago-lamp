"""The GTFS routes, stops and route directions a service date's bus events are matched to.

Bus Tracker's route and stop IDs are CTA's GTFS IDs, so each matches as it is,
and a route matches only a GTFS bus route. CTA's trips carry a direction name
beside their direction_id, such as North, which Bus Tracker gives a pattern as
its rtdir with "bound" added, such as Northbound. A route direction takes the
direction_id its trips share, and none when they don't share one, since no
direction_id would then be right. A trip without a direction name or a
direction_id says nothing about its route direction, so it is left out. A date
with no GTFS version matches nothing.
"""

from dataclasses import dataclass
from pathlib import Path

import duckdb
from lamp_duck import quote

from .inputs import InputFiles, InvalidInputError
from .tables import GTFS_BUS_DIRECTIONS, GTFS_BUS_ROUTES, GTFS_STOPS

# GTFS's route_type for a bus route.
BUS_ROUTE_TYPE = "3"
# What Bus Tracker adds to a GTFS direction name to make a pattern's rtdir.
RTDIR_SUFFIX = "bound"
DIRECTION_IDS = ("0", "1")


@dataclass(frozen=True)
class GtfsIdCounts:
    """How many IDs the date's GTFS version offers to match.

    A route direction whose trips have more than one direction_id is ambiguous
    and has none.
    """

    bus_routes: int
    stops: int
    bus_directions: int
    ambiguous_directions: int


def load_gtfs_ids(
    connection: duckdb.DuckDBPyConnection, files: InputFiles, version: str | None
) -> GtfsIdCounts:
    """Create the GTFS route, stop and direction tables, empty when the date has no version."""
    _create_empty_tables(connection)
    if version is None:
        return GtfsIdCounts(0, 0, 0, 0)
    routes = files.gtfs_table(version, "routes", ("route_id", "route_type"))
    _insert(connection, _INSERT_ROUTES, routes)
    stops = files.gtfs_table(version, "stops", ("stop_id",))
    _insert(connection, _INSERT_STOPS, stops)
    trips = files.gtfs_table(version, "trips", ("route_id", "direction_id", "direction"))
    check_direction_ids(connection, version, trips)
    _insert(connection, _INSERT_DIRECTION_GROUPS, trips)
    connection.execute(_INSERT_DIRECTIONS)
    ambiguous = _count(connection, _COUNT_AMBIGUOUS)
    connection.execute(f"DROP TABLE {_DIRECTION_GROUPS}")
    return GtfsIdCounts(
        bus_routes=_count(connection, _COUNT_ROUTES),
        stops=_count(connection, _COUNT_STOPS),
        bus_directions=_count(connection, _COUNT_DIRECTIONS),
        ambiguous_directions=ambiguous,
    )


def _create_empty_tables(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute(f"CREATE TABLE {GTFS_BUS_ROUTES} (route_id VARCHAR)")
    connection.execute(f"CREATE TABLE {GTFS_STOPS} (stop_id VARCHAR)")
    connection.execute(
        f"CREATE TABLE {GTFS_BUS_DIRECTIONS} "
        "(route_id VARCHAR, rtdir VARCHAR, direction_id INTEGER, direction VARCHAR)"
    )
    connection.execute(
        f"CREATE TEMP TABLE {_DIRECTION_GROUPS} "
        "(route_id VARCHAR, direction VARCHAR, direction_ids VARCHAR[])"
    )


def _insert(connection: duckdb.DuckDBPyConnection, query: str, path: Path) -> None:
    connection.execute(query.format(source=quote(str(path))))
    path.unlink()


def check_direction_ids(connection: duckdb.DuckDBPyConnection, version: str, trips: Path) -> None:
    """Raise InvalidInputError when a trip's direction_id is neither 0 nor 1."""
    rows = connection.execute(_UNKNOWN_DIRECTION_IDS.format(source=quote(str(trips)))).fetchall()
    if rows:
        values = ", ".join(repr(value) for (value,) in rows)
        raise InvalidInputError(
            f"GTFS version {version} has trips with the direction_id {values}, not 0 or 1"
        )


def _count(connection: duckdb.DuckDBPyConnection, query: str) -> int:
    row = connection.execute(query).fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no count for {query}")
    count: int = row[0]
    return count


# Every query below is built from constants, and each source is a quoted
# literal, so nothing is injected.

_DIRECTION_GROUPS = "gtfs_direction_groups"

_INSERT_ROUTES = (
    f"INSERT INTO {GTFS_BUS_ROUTES} "  # noqa: S608
    "SELECT DISTINCT route_id FROM read_parquet({source}) "
    f"WHERE route_id IS NOT NULL AND route_type = '{BUS_ROUTE_TYPE}'"
)

_INSERT_STOPS = (
    f"INSERT INTO {GTFS_STOPS} "  # noqa: S608
    "SELECT DISTINCT stop_id FROM read_parquet({source}) WHERE stop_id IS NOT NULL"
)

_ID_LIST = ", ".join(f"'{value}'" for value in DIRECTION_IDS)

_UNKNOWN_DIRECTION_IDS = (
    "SELECT DISTINCT direction_id FROM read_parquet({source}) "  # noqa: S608
    f"WHERE direction_id NOT IN ({_ID_LIST}) ORDER BY direction_id"
)

# Each bus route direction and every direction_id its trips have.
_INSERT_DIRECTION_GROUPS = (
    f"INSERT INTO {_DIRECTION_GROUPS} "  # noqa: S608
    "SELECT route_id, direction, list(DISTINCT direction_id ORDER BY direction_id) "
    "FROM read_parquet({source}) "
    f"WHERE route_id IN (SELECT route_id FROM {GTFS_BUS_ROUTES}) "
    "AND direction IS NOT NULL AND direction_id IS NOT NULL "
    "GROUP BY route_id, direction"
)

_INSERT_DIRECTIONS = f"""
INSERT INTO {GTFS_BUS_DIRECTIONS}
SELECT route_id, direction || '{RTDIR_SUFFIX}', CAST(direction_ids[1] AS INTEGER), direction
FROM {_DIRECTION_GROUPS}
WHERE len(direction_ids) = 1
"""  # noqa: S608

_COUNT_AMBIGUOUS = f"SELECT count(*) FROM {_DIRECTION_GROUPS} WHERE len(direction_ids) > 1"  # noqa: S608

_COUNT_ROUTES = f"SELECT count(*) FROM {GTFS_BUS_ROUTES}"  # noqa: S608
_COUNT_STOPS = f"SELECT count(*) FROM {GTFS_STOPS}"  # noqa: S608
_COUNT_DIRECTIONS = f"SELECT count(*) FROM {GTFS_BUS_DIRECTIONS}"  # noqa: S608
