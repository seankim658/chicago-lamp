"""The bus trip coverage file of a service date, scheduled trips against observed journeys.

Bus Tracker's service date runs from about 3 a.m. to 3 a.m. the next day,
while the schedule's starts at midnight. So the date's scheduled trips are
those of its own GTFS version and services that start at or after 3 a.m., and
those of the next date's that start before 3 a.m. A trip starts at the time of
its lowest stop_sequence. Times count from noon minus 12 hours, as GTFS counts
them, so they stay right on the nights the clocks change.

Each block of 3 hours, from 3 a.m. to 3 a.m. the next day, counts per GTFS
route and direction the trips that start in it and the journeys that start in
it. A journey starts at its first stop with a time, and counts only when it
has a route, a direction and a time at enough stops to be more than a
fragment. A block's seen trips are the smaller of its two counts, so a split
or extra journey never makes up for a trip that wasn't seen. Journeys can't be
matched to trips one by one, since Bus Tracker's IDs don't name GTFS trips and
a late bus fits the next trip's times as well as its own.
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
from .inputs import InputFiles, InvalidInputError
from .schedule import ScheduledDay, scheduled_day
from .tables import (
    BUS_SEGMENT_JOURNEYS,
    BUS_STOP_CROSSINGS,
    GTFS_BUS_DIRECTIONS,
    GTFS_BUS_ROUTES,
)

logger = logging.getLogger(__name__)

HOUR_SECONDS = 3600
DAY_SECONDS = 24 * HOUR_SECONDS
# Where Bus Tracker's service date begins and ends, in hours after midnight.
DAY_START_HOUR = 3
BLOCK_HOURS = 3
# A journey with a time at fewer stops than this is a fragment.
MIN_TIMED_STOPS = 5


@dataclass(frozen=True)
class CoverageCounts:
    """The date's trips seen and scheduled, and the journeys left out of the count, by reason."""

    seen_trips: int
    scheduled_trips: int
    observed_journeys: int
    without_route_or_direction: int
    too_few_timed_stops: int
    outside_the_date: int


@dataclass(frozen=True)
class _Selection:
    """The trips of one service date's services that start within a range of seconds.

    The shift moves the date's times onto the hours of the service date being
    covered, so the next date's 1 a.m. becomes hour 25.
    """

    services: ScheduledDay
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
        connection.execute(_observed_query(gathered.day))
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
    today = scheduled_day(connection, service_dates, gathered.day)
    following = scheduled_day(connection, service_dates, gathered.day + timedelta(days=1))
    day_start = DAY_START_HOUR * HOUR_SECONDS
    selections = []
    if today is not None:
        selections.append(_Selection(today, day_start, DAY_SECONDS + day_start, 0))
    if following is not None:
        selections.append(_Selection(following, 0, day_start, DAY_SECONDS))
    return selections


def _load_scheduled(
    connection: duckdb.DuckDBPyConnection, files: InputFiles, selections: list[_Selection]
) -> None:
    """Create the scheduled trip table, reading each GTFS version once."""
    connection.execute(
        f"CREATE TABLE {_SCHEDULED} (route_id VARCHAR, direction_id INTEGER, block INTEGER)"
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
        f"SELECT route_id, direction_id, {_block(f'start_seconds + {selection.shift_seconds}')} "
        f"FROM {_TRIP_STARTS} WHERE service_id IN ({services or 'NULL'}) "
        f"AND start_seconds >= {selection.first_second} "
        f"AND start_seconds < {selection.end_second}"
    )


def _block(seconds: str) -> str:
    """The block number of a time in seconds after midnight on the service date being covered."""
    since_day_start = f"({seconds} - {DAY_START_HOUR * HOUR_SECONDS})"
    return f"CAST(floor({since_day_start} / {BLOCK_HOURS * HOUR_SECONDS}) AS INTEGER)"


def _observed_query(day: date) -> str:
    """A query creating the table of the date's journeys, each with its block or why it has none."""
    return _CREATE_OBSERVED.format(
        today=_day_origin(day),
        following=_day_origin(day + timedelta(days=1)),
        today_block=_block("date_diff('second', today_origin, first_time)"),
        following_block=_block(
            f"date_diff('second', following_origin, first_time) + {DAY_SECONDS}"
        ),
    )


def _day_origin(day: date) -> str:
    """The instant GTFS counts a date's times from, which is noon minus 12 hours in Chicago."""
    noon = quote(f"{day.isoformat()} 12:00:00")
    return f"(timezone('America/Chicago', TIMESTAMP {noon}) - INTERVAL 12 HOUR)"


def _coverage_query(gathered: GatheredBusDay, pipeline_version: str) -> str:
    version = gathered.static_version
    values = {
        "service_date": f"DATE {quote(gathered.day.isoformat())}",
        "route_id": "route_id",
        "direction_id": "direction_id",
        "block_start_hour": f"{DAY_START_HOUR} + {BLOCK_HOURS} * block",
        "scheduled_trips": "coalesce(s.trips, 0)",
        "observed_journeys": "coalesce(o.journeys, 0)",
        "seen_trips": "least(coalesce(s.trips, 0), coalesce(o.journeys, 0))",
        "static_version": "NULL" if version is None else quote(version),
        "pipeline_version": quote(pipeline_version),
    }
    columns = ",\n    ".join(
        f"CAST({values[column.name]} AS {column.type.duckdb_type}) AS {identifier(column.name)}"
        for column in TRIP_COVERAGE_COLUMNS
    )
    return f"{_COUNTED}\nSELECT\n    {columns}\n{_COUNTED_JOIN}"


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
        "service date %s: %d bus journeys counted for trip coverage, %d left out with no route "
        "or direction, %d with a time at fewer than %d stops and %d starting outside the date",
        day,
        counts.observed_journeys,
        counts.without_route_or_direction,
        counts.too_few_timed_stops,
        MIN_TIMED_STOPS,
        counts.outside_the_date,
    )


# Every query below is built from constants, whole numbers and quoted
# literals, so nothing is injected.

_SCHEDULED = "bus_scheduled_trips"
_TRIP_STARTS = "gtfs_bus_trip_starts"
_OBSERVED = "bus_observed_journeys"
_TIME = r"^[0-9]+:[0-5][0-9]:[0-5][0-9]$"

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
    "SELECT b.service_id, b.route_id, TRY_CAST(b.direction_id AS INTEGER) AS direction_id,"
    "    b.direction_id AS direction_text,"
    f"   CASE WHEN regexp_matches(f.first_time, '{_TIME}') THEN"
    "        CAST(split_part(f.first_time, ':', 1) AS INTEGER) * 3600"
    "        + CAST(split_part(f.first_time, ':', 2) AS INTEGER) * 60"
    "        + CAST(split_part(f.first_time, ':', 3) AS INTEGER) END AS start_seconds "
    "FROM bus_trips b LEFT JOIN firsts f USING (trip_id)"
)

_COUNT_UNREADABLE = f"""
SELECT count(*) FILTER (WHERE start_seconds IS NULL),
    count(*) FILTER (
        WHERE direction_text IS NOT NULL AND coalesce(direction_id NOT IN (0, 1), true)
    )
FROM {_TRIP_STARTS}
"""  # noqa: S608

# Each journey with its GTFS route and direction, its first time, how many
# stops it has a time at, and its block, or the reason it isn't counted.
_CREATE_OBSERVED = (
    f"CREATE TABLE {_OBSERVED} AS "  # noqa: S608
    "WITH journeys AS ("
    "    SELECT any_value(gr.route_id) AS route_id, any_value(gd.direction_id) AS direction_id,"
    "        min(coalesce(x.arrival_dt, x.departure_dt)) AS first_time,"
    "        count(coalesce(x.arrival_dt, x.departure_dt)) AS timed_stops"
    f"   FROM {BUS_STOP_CROSSINGS} x"
    f"   JOIN {BUS_SEGMENT_JOURNEYS} u USING (tatripid, vid, segment)"
    f"   LEFT JOIN {GTFS_BUS_ROUTES} gr ON gr.route_id = x.rt"
    f"   LEFT JOIN {GTFS_BUS_DIRECTIONS} gd ON gd.route_id = x.rt AND gd.rtdir = x.rtdir"
    "    GROUP BY x.tatripid, x.vid, u.journey_start"
    "), "
    "placed AS ("
    "    SELECT *, {today} AS today_origin, {following} AS following_origin FROM journeys"
    "), "
    "blocked AS ("
    "    SELECT route_id, direction_id, timed_stops, CASE"
    "        WHEN first_time IS NULL THEN NULL"
    "        WHEN first_time < following_origin THEN {today_block}"
    "        ELSE {following_block} END AS block"
    "    FROM placed"
    ") "
    "SELECT route_id, direction_id, block, CASE"
    "    WHEN route_id IS NULL OR direction_id IS NULL THEN 'no route or direction'"
    f"   WHEN timed_stops < {MIN_TIMED_STOPS} THEN 'too few timed stops'"
    f"   WHEN block NOT BETWEEN 0 AND {24 // BLOCK_HOURS - 1} THEN 'outside the date'"
    "    END AS left_out "
    "FROM blocked"
)

_COUNTED = f"""
WITH s AS (
    SELECT route_id, direction_id, block, count(*) AS trips FROM {_SCHEDULED} GROUP BY ALL
),
o AS (
    SELECT route_id, direction_id, block, count(*) AS journeys FROM {_OBSERVED}
    WHERE left_out IS NULL GROUP BY ALL
)"""  # noqa: S608

_COUNTED_JOIN = """FROM s FULL JOIN o USING (route_id, direction_id, block)
ORDER BY route_id, direction_id, block"""

_COUNT_COVERAGE = f"""
SELECT
    (SELECT coalesce(sum(seen_trips), 0) FROM read_parquet({{source}})),
    (SELECT coalesce(sum(scheduled_trips), 0) FROM read_parquet({{source}})),
    count(*) FILTER (WHERE left_out IS NULL),
    count(*) FILTER (WHERE left_out = 'no route or direction'),
    count(*) FILTER (WHERE left_out = 'too few timed stops'),
    count(*) FILTER (WHERE left_out = 'outside the date')
FROM {_OBSERVED}
"""  # noqa: S608
