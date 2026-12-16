"""The bus trip coverage file of a service date, its scheduled trips and how many were seen.

Bus Tracker's service date runs from about 3 a.m. to 3 a.m. the next day,
while the schedule's starts at midnight. So the date's scheduled trips are
those of its own GTFS version and services that start at or after 3 a.m., and
those of the next date's that start before 3 a.m. A trip starts at the time of
its lowest stop_sequence. Times count from noon minus 12 hours, as GTFS counts
them, so they stay right on the nights the clocks change.

A scheduled trip is seen when a bus journey with a time at enough stops to be
more than a fragment is matched to it, on the date the schedule runs it. A
trip counts once however many journeys are matched to it, so a split journey
never makes up for a trip that wasn't seen. Each block of 3 hours, from 3 a.m.
to 3 a.m. the next day, counts per GTFS route and direction the trips that
start in it and how many of them were seen.
"""

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
from lamp_duck import identifier, parquet_rows, quote, write_parquet
from lamp_schemas import TRIP_COVERAGE_COLUMNS, Mode, trip_coverage_key
from lamp_storage import Store

from .bus_day import GatheredBusDay
from .day import Written
from .gtfs_ids import BUS_ROUTE_TYPE
from .gtfs_times import DAY_SECONDS, gtfs_seconds
from .inputs import InputFiles, InvalidInputError
from .schedule import ScheduledDay, scheduled_day
from .tables import BUS_JOURNEY_TRIPS, BUS_SEGMENT_JOURNEYS, BUS_STOP_CROSSINGS

logger = logging.getLogger(__name__)

HOUR_SECONDS = 3600
# Where Bus Tracker's service date begins and ends, in hours after midnight.
DAY_START_HOUR = 3
BLOCK_HOURS = 3
# A journey with a time at fewer stops than this is a fragment.
MIN_TIMED_STOPS = 5


@dataclass(frozen=True)
class CoverageCounts:
    """The date's trips seen and scheduled, and the matches that saw none of them."""

    seen_trips: int
    scheduled_trips: int
    matched_only_by_fragments: int
    seen_off_the_schedule: int


@dataclass(frozen=True)
class _Selection:
    """The trips of one service date's services that start within a range of seconds.

    The GTFS date is the date the schedule runs them on. The shift moves their
    times onto the hours of the service date being covered, so the next
    date's 1 a.m. becomes hour 25.
    """

    services: ScheduledDay
    gtfs_date: date
    first_second: int
    end_second: int
    shift_seconds: int


class TripCoverageOutput:
    def __init__(self, store: Store, pipeline_version: str) -> None:
        self._store = store
        self._pipeline_version = pipeline_version

    @property
    def name(self) -> str:
        return "bus trip coverage"

    def write(self, gathered: GatheredBusDay) -> Written:
        connection = gathered.connection
        files = InputFiles(self._store, connection, gathered.folder)
        _load_scheduled(connection, files, _selections(connection, gathered))
        connection.execute(_CREATE_MATCHED)
        path = gathered.folder / "bus_trip_coverage.parquet"
        write_parquet(connection, _coverage_query(gathered, self._pipeline_version), path)
        key = trip_coverage_key(Mode.BUS, gathered.day)
        self._store.put(key, path.read_bytes())
        _log_counts(gathered.day, _counts(connection, path))
        return Written(key, parquet_rows(connection, path))


def _selections(
    connection: duckdb.DuckDBPyConnection, gathered: GatheredBusDay
) -> list[_Selection]:
    """The parts of the service date's and the next date's schedules that fall in the date."""
    service_dates = gathered.bus.service_dates
    following_day = gathered.day + timedelta(days=1)
    today = scheduled_day(connection, service_dates, gathered.day)
    following = scheduled_day(connection, service_dates, following_day)
    day_start = DAY_START_HOUR * HOUR_SECONDS
    selections = []
    if today is not None:
        selections.append(_Selection(today, gathered.day, day_start, DAY_SECONDS + day_start, 0))
    if following is not None:
        selections.append(_Selection(following, following_day, 0, day_start, DAY_SECONDS))
    return selections


def _load_scheduled(
    connection: duckdb.DuckDBPyConnection, files: InputFiles, selections: list[_Selection]
) -> None:
    """Create the scheduled trip table, reading each GTFS version once."""
    connection.execute(
        f"CREATE TABLE {_SCHEDULED} (trip_id VARCHAR, gtfs_date DATE, route_id VARCHAR, "
        "direction_id INTEGER, block INTEGER)"
    )
    versions = sorted({selection.services.static_version for selection in selections})
    for version in versions:
        services = {
            service_id
            for selection in selections
            if selection.services.static_version == version
            for service_id in selection.services.service_ids
        }
        _load_trip_starts(connection, files, version, sorted(services))
        for selection in selections:
            if selection.services.static_version == version:
                connection.execute(_insert_scheduled(selection))
        connection.execute(f"DROP TABLE {_TRIP_STARTS}")


def _load_trip_starts(
    connection: duckdb.DuckDBPyConnection, files: InputFiles, version: str, services: list[str]
) -> None:
    """Create the table of the version's bus trips on the services, each with its start."""
    sources = {
        "routes": files.gtfs_table(version, "routes", ("route_id", "route_type")),
        "trips": files.gtfs_table(
            version, "trips", ("trip_id", "route_id", "service_id", "direction_id")
        ),
        "stop_times": files.gtfs_table(
            version,
            "stop_times",
            ("trip_id", "stop_sequence", "arrival_time", "departure_time"),
        ),
    }
    service_list = ", ".join(quote(service_id) for service_id in services) or "NULL"
    connection.execute(
        _CREATE_TRIP_STARTS.format(
            services=service_list, **{name: quote(str(path)) for name, path in sources.items()}
        )
    )
    for path in sources.values():
        path.unlink()
    _check_trip_starts(connection, version)


def _check_trip_starts(connection: duckdb.DuckDBPyConnection, version: str) -> None:
    """Raise InvalidInputError when a bus trip's start or direction can't be read."""
    row = connection.execute(_COUNT_UNREADABLE).fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no count of unreadable GTFS trips")
    no_start, bad_direction = row
    if no_start:
        raise InvalidInputError(
            f"GTFS version {version} has {no_start} bus trips with no stop time written as "
            "HH:MM:SS at their lowest whole-number stop_sequence"
        )
    if bad_direction:
        raise InvalidInputError(
            f"GTFS version {version} has {bad_direction} bus trips with a direction_id "
            "other than 0 or 1"
        )


def _insert_scheduled(selection: _Selection) -> str:
    services = ", ".join(quote(service_id) for service_id in selection.services.service_ids)
    # Every value is a whole number or a quoted literal, so nothing is injected.
    return (
        f"INSERT INTO {_SCHEDULED} "  # noqa: S608
        f"SELECT trip_id, DATE {quote(selection.gtfs_date.isoformat())}, route_id, direction_id, "
        f"{_block(f'start_seconds + {selection.shift_seconds}')} "
        f"FROM {_TRIP_STARTS} WHERE service_id IN ({services or 'NULL'}) "
        f"AND start_seconds >= {selection.first_second} "
        f"AND start_seconds < {selection.end_second}"
    )


def _block(seconds: str) -> str:
    """The block number of a time in seconds after midnight on the service date being covered."""
    since_day_start = f"({seconds} - {DAY_START_HOUR * HOUR_SECONDS})"
    return f"CAST(floor({since_day_start} / {BLOCK_HOURS * HOUR_SECONDS}) AS INTEGER)"


def _coverage_query(gathered: GatheredBusDay, pipeline_version: str) -> str:
    version = gathered.static_version
    values = {
        "service_date": f"DATE {quote(gathered.day.isoformat())}",
        "route_id": "route_id",
        "direction_id": "direction_id",
        "block_start_hour": f"{DAY_START_HOUR} + {BLOCK_HOURS} * block",
        "scheduled_trips": "scheduled",
        "seen_trips": "seen",
        "static_version": "NULL" if version is None else quote(version),
        "pipeline_version": quote(pipeline_version),
    }
    columns = ",\n    ".join(
        f"CAST({values[column.name]} AS {column.type.duckdb_type}) AS {identifier(column.name)}"
        for column in TRIP_COVERAGE_COLUMNS
    )
    return (
        f"{_COUNTED}\nSELECT\n    {columns}\nFROM counted\nORDER BY route_id, direction_id, block"
    )


def _counts(connection: duckdb.DuckDBPyConnection, path: Path) -> CoverageCounts:
    row = connection.execute(_COUNT_COVERAGE.format(source=quote(str(path)))).fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no trip coverage counts")
    return CoverageCounts(*row)


def _log_counts(day: date, counts: CoverageCounts) -> None:
    if counts.scheduled_trips == 0:
        logger.warning("service date %s has no scheduled bus trips, so no trip coverage", day)
    else:
        share = 100 * counts.seen_trips / counts.scheduled_trips
        logger.info(
            "service date %s: %d of %d scheduled bus trips seen (%.1f%%)",
            day,
            counts.seen_trips,
            counts.scheduled_trips,
            share,
        )
    logger.info(
        "service date %s: %d scheduled bus trips matched only by journeys with a time at fewer "
        "than %d stops, and %d trips seen by a journey that the date's schedule doesn't start",
        day,
        counts.matched_only_by_fragments,
        MIN_TIMED_STOPS,
        counts.seen_off_the_schedule,
    )


# Every query below is built from constants, whole numbers and quoted
# literals, so nothing is injected.

_SCHEDULED = "bus_scheduled_trips"
_TRIP_STARTS = "gtfs_bus_trip_starts"
_MATCHED = "bus_matched_trips"

# Each bus trip of the services, with the time at its lowest stop_sequence in
# seconds, null when that time can't be read.
_CREATE_TRIP_STARTS = (
    f"CREATE TABLE {_TRIP_STARTS} AS "  # noqa: S608
    "WITH bus_trips AS ("
    "    SELECT trip_id, route_id, service_id, direction_id FROM read_parquet({trips})"
    "    WHERE service_id IN ({services}) AND route_id IN ("
    "        SELECT route_id FROM read_parquet({routes})"
    f"       WHERE route_type = '{BUS_ROUTE_TYPE}')"
    "), "
    "firsts AS ("
    "    SELECT trip_id, arg_min(coalesce(departure_time, arrival_time),"
    "        TRY_CAST(stop_sequence AS INTEGER)) AS first_time"
    "    FROM read_parquet({stop_times})"
    "    WHERE trip_id IN (SELECT trip_id FROM bus_trips)"
    "        AND TRY_CAST(stop_sequence AS INTEGER) IS NOT NULL"
    "    GROUP BY trip_id"
    ") "
    "SELECT b.trip_id, b.service_id, b.route_id,"
    "    TRY_CAST(b.direction_id AS INTEGER) AS direction_id,"
    "    b.direction_id AS direction_text,"
    f"   {gtfs_seconds('f.first_time')} AS start_seconds "
    "FROM bus_trips b LEFT JOIN firsts f USING (trip_id)"
)

_COUNT_UNREADABLE = f"""
SELECT count(*) FILTER (WHERE start_seconds IS NULL),
    count(*) FILTER (
        WHERE direction_text IS NOT NULL AND coalesce(direction_id NOT IN (0, 1), true)
    )
FROM {_TRIP_STARTS}
"""  # noqa: S608

# Each GTFS trip a journey was matched to, on the date the schedule runs it,
# and whether any of its journeys has a time at enough stops to see it.
_CREATE_MATCHED = f"""
CREATE TABLE {_MATCHED} AS
WITH timed AS (
    SELECT x.tatripid, x.vid, u.journey_start,
        count(coalesce(x.arrival_dt, x.departure_dt)) AS timed_stops
    FROM {BUS_STOP_CROSSINGS} x
    JOIN {BUS_SEGMENT_JOURNEYS} u USING (tatripid, vid, segment)
    GROUP BY x.tatripid, x.vid, u.journey_start
)
SELECT m.trip_id, m.gtfs_date, bool_or(t.timed_stops >= {MIN_TIMED_STOPS}) AS seen
FROM {BUS_JOURNEY_TRIPS} m
JOIN timed t USING (tatripid, vid, journey_start)
WHERE m.trip_id IS NOT NULL
GROUP BY m.trip_id, m.gtfs_date
"""  # noqa: S608

_COUNTED = f"""
WITH counted AS (
    SELECT s.route_id, s.direction_id, s.block, count(*) AS scheduled,
        count(*) FILTER (WHERE m.seen) AS seen
    FROM {_SCHEDULED} s
    LEFT JOIN {_MATCHED} m USING (trip_id, gtfs_date)
    GROUP BY s.route_id, s.direction_id, s.block
)"""  # noqa: S608

_COUNT_COVERAGE = f"""
SELECT
    (SELECT coalesce(sum(seen_trips), 0) FROM read_parquet({{source}})),
    (SELECT coalesce(sum(scheduled_trips), 0) FROM read_parquet({{source}})),
    (SELECT count(*) FROM {_SCHEDULED} s JOIN {_MATCHED} m USING (trip_id, gtfs_date)
        WHERE NOT m.seen),
    (SELECT count(*) FROM {_MATCHED} m WHERE m.seen AND NOT EXISTS (
        SELECT 1 FROM {_SCHEDULED} s WHERE s.trip_id = m.trip_id AND s.gtfs_date = m.gtfs_date))
"""  # noqa: S608
