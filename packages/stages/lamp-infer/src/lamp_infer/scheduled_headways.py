"""The scheduled headway of each matched trip's stops, the time since the trip due there before it.

Trips are compared at each stop as the observed headways compare them, so the
two can be set side by side. Buses are compared by route and direction, and
trains by route, since a platform serves one direction. Every trip the
schedule runs is counted, whichever of the date's services it belongs to and
whether or not a vehicle was seen running it, so a cancelled trip still counts.

A trip near midnight can follow one the schedule lists on another date, so the
dates around the service date are read too, each from its own GTFS version. A
trip the schedule doesn't run on its date has no scheduled headway, since the
trips around it are another day's. Nor does a bus whose bus before belongs to
another service date, or a train due more than an hour after the train before,
as with the observed headways.
"""

import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
from lamp_duck import quote
from lamp_schemas import Mode

from .gtfs_ids import BUS_ROUTE_TYPE
from .gtfs_times import gtfs_day_start, gtfs_seconds
from .inputs import InputFiles
from .rail_gtfs import RAIL_ROUTE_TYPE
from .rail_headways import LONG_GAP_MINUTES
from .schedule import BUS_DAY_START_HOUR, ScheduledDay, scheduled_day
from .tables import (
    BUS_TRIP_STOP_TIMES,
    RAIL_TRIP_STOP_TIMES,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScheduledHeadwaySource:
    """How one mode's scheduled trips are compared, and its table of matched trips' stop times."""

    # GTFS's route_type for the mode's routes.
    route_type: str
    # The schedule dates to read, in days after the service date.
    day_offsets: tuple[int, ...]
    # Where the mode's service date begins, in hours after midnight.
    day_start_hour: int
    # The columns two trips must share to follow each other.
    grouping: tuple[str, ...]
    # SQL that is true when the trip before is too far off to give a headway.
    is_break: str
    stop_times_table: str


# A bus can't follow a trip of the date before's schedule, which ends before 3 a.m.
BUS_SCHEDULED = ScheduledHeadwaySource(
    route_type=BUS_ROUTE_TYPE,
    day_offsets=(0, 1),
    day_start_hour=BUS_DAY_START_HOUR,
    grouping=("route_id", "direction_id", "stop_id"),
    is_break="previous_service_date <> service_date",
    stop_times_table=BUS_TRIP_STOP_TIMES,
)
RAIL_SCHEDULED = ScheduledHeadwaySource(
    route_type=RAIL_ROUTE_TYPE,
    day_offsets=(-1, 0, 1),
    day_start_hour=0,
    grouping=("route_id", "stop_id"),
    is_break=f"date_diff('second', previous_arrival, arrival) > {LONG_GAP_MINUTES * 60}",
    stop_times_table=RAIL_TRIP_STOP_TIMES,
)


@dataclass(frozen=True)
class ScheduledHeadwayCounts:
    """How many stop times of matched trips have a scheduled headway, and why the others don't."""

    stop_times: int
    headways: int
    not_run_on_date: int
    first_or_after_break: int


def add_scheduled_headways(
    connection: duckdb.DuckDBPyConnection,
    files: InputFiles,
    service_dates: Path,
    day: date,
    source: ScheduledHeadwaySource,
) -> ScheduledHeadwayCounts:
    """Add each stop time's scheduled headway to the mode's table of matched trips' stop times."""
    connection.execute(_CREATE_CALLS)
    days = [day + timedelta(days=offset) for offset in source.day_offsets]
    for version, running in _days_by_version(connection, service_dates, days).items():
        _load_calls(connection, files, version, running, source)
    connection.execute(_create_headways(source))
    connection.execute(f"DROP TABLE {_CALLS}")
    connection.execute(_create_stop_times(source))
    row = connection.execute(_COUNT).fetchone()
    for table in (_HEADWAYS, source.stop_times_table):
        connection.execute(f"DROP TABLE {table}")
    connection.execute(f"ALTER TABLE {_STOP_TIMES} RENAME TO {source.stop_times_table}")
    if row is None:
        raise duckdb.Error("DuckDB returned no counts of scheduled headways")
    return ScheduledHeadwayCounts(*row)


def log_scheduled_headways(day: date, mode: Mode, counts: ScheduledHeadwayCounts) -> None:
    logger.info(
        "service date %s: %d of %d stop times of matched %s trips have a scheduled headway, "
        "%d are of trips the schedule doesn't run on their date and "
        "%d are the first at their stop or follow a break in service",
        day,
        counts.headways,
        counts.stop_times,
        mode,
        counts.not_run_on_date,
        counts.first_or_after_break,
    )


def _days_by_version(
    connection: duckdb.DuckDBPyConnection, service_dates: Path, days: Sequence[date]
) -> dict[str, list[tuple[date, ScheduledDay]]]:
    """The dates with a schedule, under the GTFS version each uses, so each is read once."""
    versions: defaultdict[str, list[tuple[date, ScheduledDay]]] = defaultdict(list)
    for day in days:
        scheduled = scheduled_day(connection, service_dates, day)
        if scheduled is not None:
            versions[scheduled.static_version].append((day, scheduled))
    return versions


def _load_calls(
    connection: duckdb.DuckDBPyConnection,
    files: InputFiles,
    version: str,
    running: Sequence[tuple[date, ScheduledDay]],
    source: ScheduledHeadwaySource,
) -> None:
    """Add every stop time of the trips the version runs on the dates."""
    routes = files.gtfs_table(version, "routes", ("route_id", "route_type"))
    trips = files.gtfs_table(
        version, "trips", ("trip_id", "route_id", "service_id", "direction_id")
    )
    stop_times = files.gtfs_table(version, "stop_times", ("trip_id", "stop_id", "arrival_time"))
    connection.execute(f"CREATE TABLE {_SERVICES} (gtfs_date DATE, service_id VARCHAR)")
    for day, scheduled in running:
        # The table name is a constant, and values are parameters.
        connection.execute(
            f"INSERT INTO {_SERVICES} SELECT ?, unnest(?)", [day, list(scheduled.service_ids)]
        )
    connection.execute(
        _CREATE_TRIPS.format(
            routes=quote(str(routes)),
            trips=quote(str(trips)),
            stop_times=quote(str(stop_times)),
            route_type=quote(source.route_type),
            day_start_seconds=source.day_start_hour * 3600,
        )
    )
    connection.execute(
        _INSERT_CALLS.format(stop_times=quote(str(stop_times)), matched=source.stop_times_table)
    )
    for table in (_SERVICES, _TRIPS):
        connection.execute(f"DROP TABLE {table}")
    for path in (routes, trips, stop_times):
        path.unlink()


# Every query below is built from constants and quoted literals, so nothing is
# injected.

_SERVICES = "headway_services"
_TRIPS = "headway_trips"
_CALLS = "headway_calls"
_HEADWAYS = "headways_due"
_STOP_TIMES = "stop_times_with_headways"

_CREATE_CALLS = (
    f"CREATE TABLE {_CALLS} (trip_id VARCHAR, gtfs_date DATE, service_date DATE, "
    "route_id VARCHAR, direction_id VARCHAR, stop_id VARCHAR, arrival TIMESTAMPTZ)"
)

# Each of the mode's trips on each date it runs, with the instant its times
# count from. A trip that starts before the mode's service date begins belongs
# to the date before.
_CREATE_TRIPS = f"""
CREATE TABLE {_TRIPS} AS
WITH running AS (
    SELECT t.trip_id, s.gtfs_date, t.route_id, t.direction_id
    FROM read_parquet({{trips}}) t
    JOIN {_SERVICES} s USING (service_id)
    JOIN read_parquet({{routes}}) r USING (route_id)
    WHERE r.route_type = {{route_type}}
),
starts AS (
    SELECT trip_id, min({gtfs_seconds("arrival_time")}) AS start_seconds
    FROM read_parquet({{stop_times}})
    WHERE trip_id IN (SELECT trip_id FROM running)
    GROUP BY trip_id
)
SELECT r.*, {gtfs_day_start("r.gtfs_date")} AS origin,
    r.gtfs_date - CASE WHEN start_seconds < {{day_start_seconds}} THEN 1 ELSE 0 END
        AS service_date
FROM running r JOIN starts USING (trip_id)
"""  # noqa: S608

# Stop times later than every matched trip's can't come before one, so they are left out.
_INSERT_CALLS = f"""
INSERT INTO {_CALLS}
SELECT * FROM (
    SELECT t.trip_id, t.gtfs_date, t.service_date, t.route_id, t.direction_id, s.stop_id,
        t.origin + to_seconds({gtfs_seconds("s.arrival_time")}) AS arrival
    FROM read_parquet({{stop_times}}) s JOIN {_TRIPS} t USING (trip_id)
)
WHERE arrival <= (SELECT max(scheduled_arrival) FROM {{matched}})
"""  # noqa: S608


def _create_headways(source: ScheduledHeadwaySource) -> str:
    """The headway of each stop time of the matched trips that run on their date.

    Trips due in the same second are taken in trip order.
    """
    return f"""
CREATE TABLE {_HEADWAYS} AS
WITH ordered AS (
    SELECT *, lag(arrival) OVER due AS previous_arrival,
        lag(service_date) OVER due AS previous_service_date
    FROM {_CALLS}
    WINDOW due AS (
        PARTITION BY {", ".join(source.grouping)} ORDER BY arrival, trip_id, gtfs_date
    )
)
SELECT trip_id, gtfs_date, stop_id, arrival AS scheduled_arrival,
    CASE WHEN NOT ({source.is_break})
        THEN date_diff('second', previous_arrival, arrival) END AS headway_seconds
FROM ordered
WHERE (trip_id, gtfs_date) IN (SELECT (trip_id, gtfs_date) FROM {source.stop_times_table})
"""  # noqa: S608


def _create_stop_times(source: ScheduledHeadwaySource) -> str:
    """The stop times with their headways, and whether the schedule runs their trip on its date."""
    return f"""
CREATE TABLE {_STOP_TIMES} AS
SELECT s.*, h.headway_seconds AS scheduled_headway_seconds,
    h.trip_id IS NOT NULL AS runs_on_date
FROM {source.stop_times_table} s
LEFT JOIN {_HEADWAYS} h USING (trip_id, gtfs_date, stop_id, scheduled_arrival)
"""  # noqa: S608


_COUNT = f"""
SELECT count(*), count(scheduled_headway_seconds), count(*) FILTER (WHERE NOT runs_on_date),
    count(*) FILTER (WHERE runs_on_date AND scheduled_headway_seconds IS NULL)
FROM {_STOP_TIMES}
"""  # noqa: S608
