"""A service date's scheduled trips counted against those seen, the same way for every mode.

A mode says when its service date begins, which GTFS routes are its own, and
which GTFS trip each of its journeys was matched to. The date's scheduled
trips are those of its own GTFS version and services that start at or after
that hour, and those of the next date's that start before it. A trip starts at
the time of its lowest stop_sequence. Times count from noon minus 12 hours, as
GTFS counts them, so they stay right on the nights the clocks change.

A scheduled trip is seen when a journey with a time at enough stops to be more
than a fragment is matched to it, on the date the schedule runs it. A trip
counts once however many journeys are matched to it, so a split journey never
makes up for a trip that wasn't seen. Each block of 3 hours, from the hour the
service date begins, counts per GTFS route and direction the trips that start
in it and how many of them were seen.

A scheduled trip that wasn't seen counts as cancelled when a trip update of
the date's two collection dates marks it CANCELED. The mark either names the
trip's own ID with a start date that gives the date the schedule runs it, or,
for a detoured trip, names it as the affected trip of a trip modification. A
modification gives no start date, so it counts for the date's trip of that ID
when it was marked within the hours of the service date. A mark can also give
the trip's short number, schd_trip_id, which counts when only one of the
date's scheduled trips has it. A trip that was seen counts as seen whatever
marks it, since it ran.

CTA's feed can name trips of another day's timetable when it changes a day's
service without changing the schedule. Such a trip, seen but not run by the
date's services, counts as unscheduled in the block it would have started in,
and never as scheduled or seen, so a share can't pass 100%.
"""

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
from lamp_duck import identifier, parquet_rows, quote, write_parquet
from lamp_schemas import GTFSRT_TRIP_UPDATE_TABLE, TRIP_COVERAGE_COLUMNS, Mode, trip_coverage_key
from lamp_storage import Store

from .day import Written
from .gtfs_times import DAY_SECONDS, gtfs_day_start, gtfs_seconds, gtfs_service_date
from .inputs import InputFiles, InvalidInputError
from .schedule import ScheduledDay, scheduled_day

logger = logging.getLogger(__name__)

HOUR_SECONDS = 3600
BLOCK_HOURS = 3
# A journey with a time at fewer stops than this is a fragment.
MIN_TIMED_STOPS = 5


@dataclass(frozen=True)
class CoverageSource:
    """One mode's service date, routes and matched journeys.

    The journeys query gives the GTFS trip each journey was matched to, the
    date the schedule runs that trip, and how many stops the journey has a
    time at, as trip_id, gtfs_date and timed_stops.
    """

    mode: Mode
    # GTFS's route_type for the mode's routes.
    route_type: str
    # Where the mode's service date begins and ends, in hours after midnight.
    day_start_hour: int
    journeys: str
    # A GTFS route of the mode whose trips can't be seen, so they aren't counted.
    left_out_route: str | None = None


@dataclass(frozen=True)
class CoverageDay:
    """A service date gathered for one mode, with the connection holding its journeys."""

    day: date
    folder: Path
    service_dates: Path
    static_version: str | None
    connection: duckdb.DuckDBPyConnection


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
    unscheduled_trips: int
    seen_outside_the_date: int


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


class TripCoverageWriter:
    def __init__(self, store: Store, source: CoverageSource, pipeline_version: str) -> None:
        self._store = store
        self._source = source
        self._pipeline_version = pipeline_version

    def write(self, covered: CoverageDay) -> Written:
        """Count the date's trips and store its coverage file, replacing any earlier one."""
        connection, source = covered.connection, self._source
        files = InputFiles(self._store, connection, covered.folder)
        _load_cancel_marks(connection, files, covered.day)
        connection.execute(_matched_query(source))
        _load_date_trips(connection, files, source, _selections(covered, source))
        connection.execute(_cancelled_query(covered.day, source))
        path = covered.folder / f"{source.mode.value}_trip_coverage.parquet"
        query = _coverage_query(covered, source, self._pipeline_version)
        write_parquet(connection, query, path)
        key = trip_coverage_key(source.mode, covered.day)
        self._store.put(key, path.read_bytes())
        _log_counts(covered.day, source.mode, _counts(connection, path))
        return Written(key, parquet_rows(connection, path))


def _selections(covered: CoverageDay, source: CoverageSource) -> list[_Selection]:
    """The parts of the service date's and the next date's schedules that fall in the date."""
    following_day = covered.day + timedelta(days=1)
    today = scheduled_day(covered.connection, covered.service_dates, covered.day)
    day_start = source.day_start_hour * HOUR_SECONDS
    selections = []
    if today is not None:
        selections.append(_Selection(today, covered.day, day_start, DAY_SECONDS + day_start, 0))
    if day_start == 0:
        return selections
    following = scheduled_day(covered.connection, covered.service_dates, following_day)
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


def _cancelled_query(day: date, source: CoverageSource) -> str:
    """A query creating the table of the date's scheduled trips a mark cancels, by kind of mark."""
    start = _day_start_instant(day, source)
    end = _day_start_instant(day + timedelta(days=1), source)
    return _CREATE_CANCELLED.format(start=start, end=end)


def _day_start_instant(day: date, source: CoverageSource) -> str:
    """The instant the mode's service date begins, at its hour as GTFS counts the date's times."""
    origin = gtfs_day_start(f"DATE {quote(day.isoformat())}")
    return f"({origin} + INTERVAL {source.day_start_hour} HOUR)"


def _matched_query(source: CoverageSource) -> str:
    """A query creating the table of the GTFS trips the mode's journeys were matched to.

    Each trip is on the date the schedule runs it, with whether any of its
    journeys has a time at enough stops to see it.
    """
    return f"""
CREATE TABLE {_MATCHED} AS
SELECT trip_id, gtfs_date, bool_or(timed_stops >= {MIN_TIMED_STOPS}) AS seen
FROM ({source.journeys})
GROUP BY trip_id, gtfs_date
"""  # noqa: S608


def _load_date_trips(
    connection: duckdb.DuckDBPyConnection,
    files: InputFiles,
    source: CoverageSource,
    selections: list[_Selection],
) -> None:
    """Create the table of the date's scheduled and unscheduled trips.

    Each GTFS version is read once.
    """
    connection.execute(
        f"CREATE TABLE {_DATE_TRIPS} (trip_id VARCHAR, schd_trip_id VARCHAR, gtfs_date DATE, "
        "route_id VARCHAR, "
        "direction_id INTEGER, start_seconds INTEGER, block INTEGER, scheduled BOOLEAN)"
    )
    versions = sorted({selection.services.static_version for selection in selections})
    for version in versions:
        services = {
            service_id
            for selection in selections
            if selection.services.static_version == version
            for service_id in selection.services.service_ids
        }
        _load_trip_starts(connection, files, source, version, sorted(services))
        for selection in selections:
            if selection.services.static_version == version:
                connection.execute(_insert_date_trips(source, selection))
                _warn_of_late_starts(connection, source, selection)
        connection.execute(f"DROP TABLE {_TRIP_STARTS}")


def _warn_of_late_starts(
    connection: duckdb.DuckDBPyConnection, source: CoverageSource, selection: _Selection
) -> None:
    """Log a warning when a trip starts too late for its own service date and any other's.

    Trips of the next date's schedule that start past the selection belong to
    that date, so only a selection reaching past midnight is checked.
    """
    if selection.end_second < DAY_SECONDS:
        return
    services = ", ".join(quote(service_id) for service_id in selection.services.service_ids)
    # Every value is a whole number or a quoted literal, so nothing is injected.
    row = connection.execute(
        f"SELECT count(*) FROM {_TRIP_STARTS} "  # noqa: S608
        f"WHERE service_id IN ({services or 'NULL'}) AND start_seconds >= {selection.end_second}"
    ).fetchone()
    if row is not None and row[0]:
        logger.warning(
            "service date %s: %d scheduled %s trips start after the service date ends, so they "
            "count in no file",
            selection.gtfs_date,
            row[0],
            source.mode,
        )


def _load_trip_starts(
    connection: duckdb.DuckDBPyConnection,
    files: InputFiles,
    source: CoverageSource,
    version: str,
    services: list[str],
) -> None:
    """Create the table of the mode's trips on the services or seen, each with its start."""
    sources = {
        "routes": files.gtfs_table(version, "routes", ("route_id", "route_type")),
        "trips": files.gtfs_table(
            version, "trips", ("trip_id", "route_id", "service_id", "direction_id", "schd_trip_id")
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
            services=service_list,
            route_type=quote(source.route_type),
            left_out_route="NULL"
            if source.left_out_route is None
            else quote(source.left_out_route),
            **{name: quote(str(path)) for name, path in sources.items()},
        )
    )
    for path in sources.values():
        path.unlink()
    _check_trip_starts(connection, source.mode, version)


def _check_trip_starts(connection: duckdb.DuckDBPyConnection, mode: Mode, version: str) -> None:
    """Raise InvalidInputError when a trip's start or direction can't be read."""
    row = connection.execute(_COUNT_UNREADABLE).fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no count of unreadable GTFS trips")
    no_start, bad_direction = row
    if no_start:
        raise InvalidInputError(
            f"GTFS version {version} has {no_start} {mode} trips with no stop time written as "
            "HH:MM:SS at their lowest whole-number stop_sequence"
        )
    if bad_direction:
        raise InvalidInputError(
            f"GTFS version {version} has {bad_direction} {mode} trips with a direction_id "
            "other than 0 or 1"
        )


def _insert_date_trips(source: CoverageSource, selection: _Selection) -> str:
    """A query adding the selection's scheduled trips, and seen ones its services don't run."""
    services = ", ".join(quote(service_id) for service_id in selection.services.service_ids)
    gtfs_date = f"DATE {quote(selection.gtfs_date.isoformat())}"
    block = _block(source, f"start_seconds + {selection.shift_seconds}")
    # Every value is a whole number or a quoted literal, so nothing is injected.
    return f"""
INSERT INTO {_DATE_TRIPS}
WITH starting AS (
    SELECT trip_id, schd_trip_id, {gtfs_date} AS gtfs_date, route_id, direction_id, start_seconds,
        {block} AS block, service_id IN ({services or "NULL"}) IS TRUE AS scheduled
    FROM {_TRIP_STARTS}
    WHERE start_seconds >= {selection.first_second} AND start_seconds < {selection.end_second}
)
SELECT * FROM starting s
WHERE s.scheduled OR EXISTS (
    SELECT 1 FROM {_MATCHED} m
    WHERE m.seen AND m.trip_id = s.trip_id AND m.gtfs_date = s.gtfs_date
)
"""  # noqa: S608


def _block(source: CoverageSource, seconds: str) -> str:
    """The block number of a time in seconds after midnight on the service date being covered."""
    since_day_start = f"({seconds} - {source.day_start_hour * HOUR_SECONDS})"
    return f"CAST(floor({since_day_start} / {BLOCK_HOURS * HOUR_SECONDS}) AS INTEGER)"


def _coverage_query(covered: CoverageDay, source: CoverageSource, pipeline_version: str) -> str:
    version = covered.static_version
    values = {
        "service_date": f"DATE {quote(covered.day.isoformat())}",
        "route_id": "route_id",
        "direction_id": "direction_id",
        "block_start_hour": f"{source.day_start_hour} + {BLOCK_HOURS} * block",
        "scheduled_trips": "scheduled",
        "seen_trips": "seen",
        "cancelled_trips": "cancelled",
        "unscheduled_trips": "unscheduled",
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


def _log_counts(day: date, mode: Mode, counts: CoverageCounts) -> None:
    _log_share(day, mode, counts)
    logger.info(
        "service date %s: %d scheduled %s trips cancelled under their own trip ID and %d "
        "through a trip modification, and %d marked cancelled but seen",
        day,
        counts.cancelled_by_trip_id,
        mode,
        counts.cancelled_by_modification,
        counts.marked_cancelled_but_seen,
    )
    logger.info(
        "service date %s: %d scheduled %s trips matched only by journeys with a time at fewer "
        "than %d stops, %d trips seen that the date's schedule doesn't run, and %d seen that "
        "start outside the service date",
        day,
        counts.matched_only_by_fragments,
        mode,
        MIN_TIMED_STOPS,
        counts.unscheduled_trips,
        counts.seen_outside_the_date,
    )


def _log_share(day: date, mode: Mode, counts: CoverageCounts) -> None:
    """Log the share of the date's scheduled trips not cancelled that were seen."""
    if counts.scheduled_trips == 0:
        logger.warning("service date %s has no scheduled %s trips, so no trip coverage", day, mode)
        return
    running = counts.scheduled_trips - counts.cancelled_trips
    if running == 0:
        logger.warning(
            "service date %s: all %d scheduled %s trips were cancelled, so no share",
            day,
            counts.scheduled_trips,
            mode,
        )
        return
    logger.info(
        "service date %s: %d of %d scheduled %s trips seen and %d cancelled, "
        "so %.1f%% of those not cancelled were seen",
        day,
        counts.seen_trips,
        counts.scheduled_trips,
        mode,
        counts.cancelled_trips,
        100 * counts.seen_trips / running,
    )


# Every query below is built from constants, whole numbers and quoted
# literals, so nothing is injected.

_DATE_TRIPS = "date_trips"
_TRIP_STARTS = "gtfs_trip_starts"
_MATCHED = "matched_trips"
_CANCEL_MARKS = "gtfsrt_cancel_marks"
_CANCELLED = "cancelled_trips"

# Each of the mode's trips on the services or seen by a journey, with the time at its
# lowest stop_sequence in seconds, null when that time can't be read.
_CREATE_TRIP_STARTS = (
    f"CREATE TABLE {_TRIP_STARTS} AS "  # noqa: S608
    "WITH mode_trips AS ("
    "    SELECT trip_id, schd_trip_id, route_id, service_id, direction_id"
    "    FROM read_parquet({trips})"
    "    WHERE (service_id IN ({services})"
    f"        OR trip_id IN (SELECT trip_id FROM {_MATCHED} WHERE seen)) AND route_id IN ("
    "        SELECT route_id FROM read_parquet({routes})"
    "        WHERE route_type = {route_type} AND route_id IS DISTINCT FROM {left_out_route})"
    "), "
    "firsts AS ("
    "    SELECT trip_id, arg_min(coalesce(departure_time, arrival_time),"
    "        TRY_CAST(stop_sequence AS INTEGER)) AS first_time"
    "    FROM read_parquet({stop_times})"
    "    WHERE trip_id IN (SELECT trip_id FROM mode_trips)"
    "        AND TRY_CAST(stop_sequence AS INTEGER) IS NOT NULL"
    "    GROUP BY trip_id"
    ") "
    "SELECT t.trip_id, t.schd_trip_id, t.service_id, t.route_id,"
    "    TRY_CAST(t.direction_id AS INTEGER) AS direction_id,"
    "    t.direction_id AS direction_text,"
    f"   {gtfs_seconds('f.first_time')} AS start_seconds "
    "FROM mode_trips t LEFT JOIN firsts f USING (trip_id)"
)

_COUNT_UNREADABLE = f"""
SELECT count(*) FILTER (WHERE start_seconds IS NULL),
    count(*) FILTER (
        WHERE direction_text IS NOT NULL AND coalesce(direction_id NOT IN (0, 1), true)
    )
FROM {_TRIP_STARTS}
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

# Each scheduled trip a mark cancels, and which kinds of mark cancel it. A mark
# names a trip by its ID, or by a short number no other trip of its date has. A
# mark of the trip's own ID must give its GTFS date, and a modification's mark
# must fall between the start and end of the service date.
_CREATE_CANCELLED = f"""
CREATE TABLE {_CANCELLED} AS
WITH named AS (
    SELECT trip_id AS name, trip_id, gtfs_date, start_seconds
    FROM {_DATE_TRIPS} WHERE scheduled
    UNION ALL
    SELECT schd_trip_id, any_value(trip_id), gtfs_date, any_value(start_seconds)
    FROM {_DATE_TRIPS}
    WHERE scheduled AND schd_trip_id NOT IN (SELECT trip_id FROM {_DATE_TRIPS})
    GROUP BY schd_trip_id, gtfs_date
    HAVING count(*) = 1
),
marked AS (
    SELECT s.trip_id, s.gtfs_date, false AS modified
    FROM named s
    JOIN {_CANCEL_MARKS} k ON k.trip_trip_id = s.name
    WHERE NOT k.modified AND {_MARKED_DATE} = s.gtfs_date
    UNION ALL
    SELECT s.trip_id, s.gtfs_date, true AS modified
    FROM named s
    JOIN {_CANCEL_MARKS} k ON k.affected_trip_id = s.name
    WHERE k.modified
        AND k.timestamp_utc >= {{start}} AND k.timestamp_utc < {{end}}
)
SELECT trip_id, gtfs_date, bool_or(NOT modified) AS by_trip_id,
    bool_or(modified) AS by_modification
FROM marked
GROUP BY trip_id, gtfs_date
"""  # noqa: S608

# Each of the date's trips, whether the schedule runs it, and whether it was seen
# and cancelled. An unscheduled trip is here because it was seen.
_FATES = f"""
SELECT s.trip_id, s.gtfs_date, s.route_id, s.direction_id, s.block, s.scheduled,
    s.scheduled AND coalesce(m.seen, false) AS seen,
    c.trip_id IS NOT NULL AND NOT coalesce(m.seen, false) AS cancelled,
    c.trip_id IS NOT NULL AND coalesce(m.seen, false) AS marked_but_seen,
    coalesce(c.by_trip_id, false) AS by_trip_id,
    coalesce(c.by_modification, false) AS by_modification,
    m.trip_id IS NOT NULL AND NOT m.seen AS only_fragments
FROM {_DATE_TRIPS} s
LEFT JOIN {_MATCHED} m ON m.trip_id = s.trip_id AND m.gtfs_date = s.gtfs_date
LEFT JOIN {_CANCELLED} c ON c.trip_id = s.trip_id AND c.gtfs_date = s.gtfs_date
"""  # noqa: S608

_COUNTED = f"""
WITH counted AS (
    SELECT route_id, direction_id, block,
        count(*) FILTER (WHERE scheduled) AS scheduled,
        count(*) FILTER (WHERE seen) AS seen,
        count(*) FILTER (WHERE cancelled) AS cancelled,
        count(*) FILTER (WHERE NOT scheduled) AS unscheduled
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
    (SELECT coalesce(sum(unscheduled_trips), 0) FROM read_parquet({{source}})),
    (SELECT count(*) FROM {_MATCHED} m WHERE m.seen AND NOT EXISTS (
        SELECT 1 FROM {_DATE_TRIPS} s WHERE s.trip_id = m.trip_id AND s.gtfs_date = m.gtfs_date))
"""  # noqa: S608
