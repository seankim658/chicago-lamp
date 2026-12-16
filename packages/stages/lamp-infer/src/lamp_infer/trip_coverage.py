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

A scheduled trip that wasn't seen counts as cancelled when a trip update of
the date's two collection dates marks it CANCELED. The mark either names the
trip's own ID with a start date that gives the date the schedule runs it, or,
for a detoured trip, names it as the affected trip of a trip modification. A
modification gives no start date, so it counts for the date's trip of that ID
when it was marked between 3 a.m. on the service date and 3 a.m. the next. A
trip that was seen counts as seen whatever marks it, since it ran.
"""

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
from lamp_duck import identifier, parquet_rows, quote, write_parquet
from lamp_schemas import GTFSRT_TRIP_UPDATE_TABLE, TRIP_COVERAGE_COLUMNS, Mode, trip_coverage_key
from lamp_storage import Store

from .bus_day import GatheredBusDay
from .day import Written
from .gtfs_ids import BUS_ROUTE_TYPE
from .gtfs_times import DAY_SECONDS, gtfs_day_start, gtfs_seconds, gtfs_service_date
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
    """The date's trips seen, scheduled and cancelled, and the marks and matches behind them.

    A trip cancelled by both kinds of mark counts toward both.
    """

    seen_trips: int
    scheduled_trips: int
    cancelled_trips: int
    cancelled_by_trip_id: int
    cancelled_by_modification: int
    marked_cancelled_but_seen: int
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
        _load_cancel_marks(connection, files, gathered.day)
        _load_scheduled(connection, files, _selections(connection, gathered))
        connection.execute(_CREATE_MATCHED)
        connection.execute(_cancelled_query(gathered.day))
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


def _load_cancel_marks(connection: duckdb.DuckDBPyConnection, files: InputFiles, day: date) -> None:
    """Create the table of the CANCELED marks in the trip updates of the date's collection dates."""
    paths = [
        files.compacted(GTFSRT_TRIP_UPDATE_TABLE, collection_date).path
        for collection_date in (day, day + timedelta(days=1))
    ]
    sources = ", ".join(quote(str(path)) for path in paths)
    connection.execute(_CREATE_CANCEL_MARKS.format(sources=sources))
    for path in paths:
        path.unlink()


def _cancelled_query(day: date) -> str:
    """A query creating the table of the date's scheduled trips a mark cancels, by kind of mark."""
    start = _day_start_instant(day)
    end = _day_start_instant(day + timedelta(days=1))
    return _CREATE_CANCELLED.format(start=start, end=end)


def _day_start_instant(day: date) -> str:
    """The instant Bus Tracker's service date begins, 3 a.m. as GTFS counts the date's times."""
    origin = gtfs_day_start(f"DATE {quote(day.isoformat())}")
    return f"({origin} + INTERVAL {DAY_START_HOUR} HOUR)"


def _load_scheduled(
    connection: duckdb.DuckDBPyConnection, files: InputFiles, selections: list[_Selection]
) -> None:
    """Create the scheduled trip table, reading each GTFS version once."""
    connection.execute(
        f"CREATE TABLE {_SCHEDULED} (trip_id VARCHAR, gtfs_date DATE, route_id VARCHAR, "
        "direction_id INTEGER, start_seconds INTEGER, block INTEGER)"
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
        f"start_seconds, {_block(f'start_seconds + {selection.shift_seconds}')} "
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
        "cancelled_trips": "cancelled",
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
    _log_share(day, counts)
    logger.info(
        "service date %s: %d scheduled bus trips cancelled under their own trip ID and %d "
        "through a trip modification, and %d marked cancelled but seen",
        day,
        counts.cancelled_by_trip_id,
        counts.cancelled_by_modification,
        counts.marked_cancelled_but_seen,
    )
    logger.info(
        "service date %s: %d scheduled bus trips matched only by journeys with a time at fewer "
        "than %d stops, and %d trips seen by a journey that the date's schedule doesn't start",
        day,
        counts.matched_only_by_fragments,
        MIN_TIMED_STOPS,
        counts.seen_off_the_schedule,
    )


def _log_share(day: date, counts: CoverageCounts) -> None:
    """Log the share of the date's scheduled trips not cancelled that were seen."""
    if counts.scheduled_trips == 0:
        logger.warning("service date %s has no scheduled bus trips, so no trip coverage", day)
        return
    running = counts.scheduled_trips - counts.cancelled_trips
    if running == 0:
        logger.warning(
            "service date %s: all %d scheduled bus trips were cancelled, so no share",
            day,
            counts.scheduled_trips,
        )
        return
    logger.info(
        "service date %s: %d of %d scheduled bus trips seen and %d cancelled, "
        "so %.1f%% of those not cancelled were seen",
        day,
        counts.seen_trips,
        counts.scheduled_trips,
        counts.cancelled_trips,
        100 * counts.seen_trips / running,
    )


# Every query below is built from constants, whole numbers and quoted
# literals, so nothing is injected.

_SCHEDULED = "bus_scheduled_trips"
_TRIP_STARTS = "gtfs_bus_trip_starts"
_MATCHED = "bus_matched_trips"
_CANCEL_MARKS = "gtfsrt_cancel_marks"
_CANCELLED = "bus_cancelled_trips"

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

# Each trip update row that marks a trip CANCELED, and whether it marks a
# detoured trip through its trip modification.
_CREATE_CANCEL_MARKS = (
    f"CREATE TABLE {_CANCEL_MARKS} AS "  # noqa: S608
    "SELECT trip_trip_id, trip_start_date, trip_start_time,"
    "    trip_modified_trip_modifications_id IS NOT NULL AS modified,"
    "    trip_modified_trip_affected_trip_id AS affected_trip_id, timestamp_utc "
    "FROM read_parquet([{sources}]) "
    "WHERE trip_schedule_relationship = 'CANCELED'"
)

# The GTFS date a mark of a trip's own ID gives, by the trip's start in the schedule.
_MARKED_DATE = gtfs_service_date("k.trip_start_date", "k.trip_start_time", "s.start_seconds")

# Each scheduled trip a mark cancels, and which kinds of mark cancel it. A
# mark of the trip's own ID must give its GTFS date, and a modification's mark
# must fall between the start and end of the service date.
_CREATE_CANCELLED = f"""
CREATE TABLE {_CANCELLED} AS
WITH marked AS (
    SELECT s.trip_id, s.gtfs_date, false AS modified
    FROM {_SCHEDULED} s
    JOIN {_CANCEL_MARKS} k ON k.trip_trip_id = s.trip_id
    WHERE NOT k.modified AND {_MARKED_DATE} = s.gtfs_date
    UNION ALL
    SELECT s.trip_id, s.gtfs_date, true AS modified
    FROM {_SCHEDULED} s
    JOIN {_CANCEL_MARKS} k ON k.affected_trip_id = s.trip_id
    WHERE k.modified AND k.timestamp_utc >= {{start}} AND k.timestamp_utc < {{end}}
)
SELECT trip_id, gtfs_date, bool_or(NOT modified) AS by_trip_id,
    bool_or(modified) AS by_modification
FROM marked
GROUP BY trip_id, gtfs_date
"""  # noqa: S608

# Each scheduled trip, whether it was seen and whether it was cancelled.
_FATES = f"""
SELECT s.trip_id, s.gtfs_date, s.route_id, s.direction_id, s.block,
    coalesce(m.seen, false) AS seen,
    c.trip_id IS NOT NULL AND NOT coalesce(m.seen, false) AS cancelled,
    c.trip_id IS NOT NULL AND coalesce(m.seen, false) AS marked_but_seen,
    coalesce(c.by_trip_id, false) AS by_trip_id,
    coalesce(c.by_modification, false) AS by_modification,
    m.trip_id IS NOT NULL AND NOT m.seen AS only_fragments
FROM {_SCHEDULED} s
LEFT JOIN {_MATCHED} m ON m.trip_id = s.trip_id AND m.gtfs_date = s.gtfs_date
LEFT JOIN {_CANCELLED} c ON c.trip_id = s.trip_id AND c.gtfs_date = s.gtfs_date
"""  # noqa: S608

_COUNTED = f"""
WITH counted AS (
    SELECT route_id, direction_id, block, count(*) AS scheduled,
        count(*) FILTER (WHERE seen) AS seen,
        count(*) FILTER (WHERE cancelled) AS cancelled
    FROM ({_FATES})
    GROUP BY route_id, direction_id, block
)"""  # noqa: S608

_COUNT_COVERAGE = f"""
WITH fates AS ({_FATES})
SELECT
    (SELECT coalesce(sum(seen_trips), 0) FROM read_parquet({{source}})),
    (SELECT coalesce(sum(scheduled_trips), 0) FROM read_parquet({{source}})),
    (SELECT coalesce(sum(cancelled_trips), 0) FROM read_parquet({{source}})),
    (SELECT count(*) FROM fates WHERE cancelled AND by_trip_id),
    (SELECT count(*) FROM fates WHERE cancelled AND by_modification),
    (SELECT count(*) FROM fates WHERE marked_but_seen),
    (SELECT count(*) FROM fates WHERE only_fragments),
    (SELECT count(*) FROM {_MATCHED} m WHERE m.seen AND NOT EXISTS (
        SELECT 1 FROM {_SCHEDULED} s WHERE s.trip_id = m.trip_id AND s.gtfs_date = m.gtfs_date))
"""  # noqa: S608
