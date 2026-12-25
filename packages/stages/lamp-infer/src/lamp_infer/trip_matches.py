"""Each observed trip's GTFS trip, named by the GTFS-Realtime positions of its vehicle.

A trip takes the GTFS trip that most of its vehicle's positions name between
its first and last timed stops. A GTFS trip is its ID and start date together,
since a trip ID runs on every date of its service. A trip has no match when no
position falls within it, when two GTFS trips are named equally often, when the
date's GTFS version has no trip with the ID, when that trip runs another route,
or when fewer than half of the trip's timed stops are stops of that trip. A
trip matched to one whose stops it mostly didn't use has a wrong ID, such as
the same run's trip in the other direction. A name that is the trip's short
number counts as its ID, so a trip named both ways isn't split. The first
positions of a trip often still name the trip before, so a majority, not the
first position, decides.

A bus's positions are those of its bus number. A train's are those of its run
number on its line, since run numbers repeat across lines.

A matched trip's times are read on the date the schedule runs it, its start
date, or the day after when CTA writes its start as 24:00 or later for a trip
the schedule starts before midnight. CTA dates a bus after midnight by Bus
Tracker's service day, while the schedule lists it on the next date.

A matched trip's destination is the last sign its stop times give. The signs
of a trip round the Loop change on the way, and CTA leaves the last stops of
some trips without one.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
from lamp_duck import quote

from .gtfs_times import gtfs_day_start, gtfs_seconds, gtfs_service_date
from .inputs import CompactedFile, InputFiles
from .tables import (
    BUS_JOURNEY_TRIPS,
    BUS_SEGMENT_JOURNEYS,
    BUS_STOP_CROSSINGS,
    BUS_TRIP_STOP_TIMES,
    GTFS_BUS_ROUTES,
    GTFSRT_TRIP_POSITIONS,
    RAIL_STATION_ARRIVALS,
    RAIL_TRIP_MATCHES,
    RAIL_TRIP_STOP_TIMES,
)
from .trip_names import TRIP_NAME_COLUMNS, resolve_short_names

# Why a trip has no match, as the match table records it.
NO_POSITION = "no position"
TIE = "tie"
NOT_IN_SCHEDULE = "not in schedule"
OTHER_ROUTE = "other route"
FEW_SHARED_STOPS = "few shared stops"


@dataclass(frozen=True)
class MatchCounts:
    """How many trips were matched to a GTFS trip, and why the rest were not.

    The trips matched by a short number had positions that gave one in place of the trip's ID.
    """

    trips: int
    matched: int
    by_short_number: int
    no_position: int
    tie: int
    not_in_schedule: int
    other_route: int
    few_shared_stops: int


@dataclass(frozen=True)
class MatchInputs:
    """The GTFS version trips are matched to, the date map, and the positions that name them."""

    version: str | None
    service_dates: Path
    positions: Sequence[CompactedFile]


@dataclass(frozen=True)
class MatchSource:
    """One mode's observed trips, how its positions are found, and the tables matching writes.

    The spans query gives each trip's key columns, its vehicle, its line or
    null, its GTFS route or null, and the instants of its first and last timed
    stops. The timed stops query gives each trip's key columns and the GTFS
    stop of each of its timed events. The position condition says which
    positions are the trip's vehicle, with the span as s and the position as p.
    """

    spans: str
    timed_stops: str
    keys: tuple[str, ...]
    same_vehicle: str
    matches_table: str
    stop_times_table: str


# A bus journey is named by its Bus Tracker trip, bus and first ping.
BUS_MATCHING = MatchSource(
    spans=f"""
SELECT x.tatripid, x.vid, u.journey_start, x.vid AS vehicle, NULL AS line,
    any_value(r.route_id) AS route_id,
    min(coalesce(x.arrival_dt, x.departure_dt)) AS first_time,
    max(coalesce(x.departure_dt, x.arrival_dt)) AS last_time
FROM {BUS_STOP_CROSSINGS} x
JOIN {BUS_SEGMENT_JOURNEYS} u USING (tatripid, vid, segment)
LEFT JOIN {GTFS_BUS_ROUTES} r ON r.route_id = x.rt
GROUP BY x.tatripid, x.vid, u.journey_start
""",  # noqa: S608
    timed_stops=f"""
SELECT x.tatripid, x.vid, u.journey_start, x.stpid AS stop_id
FROM {BUS_STOP_CROSSINGS} x
JOIN {BUS_SEGMENT_JOURNEYS} u USING (tatripid, vid, segment)
WHERE coalesce(x.arrival_dt, x.departure_dt) IS NOT NULL
""",  # noqa: S608
    keys=("tatripid", "vid", "journey_start"),
    same_vehicle="p.vehicle_id = s.vehicle",
    matches_table=BUS_JOURNEY_TRIPS,
    stop_times_table=BUS_TRIP_STOP_TIMES,
)


def rail_matching(day: date) -> MatchSource:
    """The rail trips of a service date, each named by its trip key."""
    # The table name is a constant and the date a quoted literal, so nothing is injected.
    spans = f"""
SELECT trip_key, any_value(rn) AS vehicle, any_value(line) AS line,
    any_value(route_id) AS route_id, min(arrival_dt) AS first_time,
    max(arrival_dt) AS last_time
FROM {RAIL_STATION_ARRIVALS}
WHERE service_date = DATE {quote(day.isoformat())}
GROUP BY trip_key
"""  # noqa: S608
    timed_stops = f"""
SELECT trip_key, stop_id FROM {RAIL_STATION_ARRIVALS}
WHERE service_date = DATE {quote(day.isoformat())} AND arrival_dt IS NOT NULL
"""  # noqa: S608
    return MatchSource(
        spans=spans,
        timed_stops=timed_stops,
        keys=("trip_key",),
        same_vehicle="p.vehicle_id = s.vehicle AND lower(p.trip_route_id) = lower(s.line)",
        matches_table=RAIL_TRIP_MATCHES,
        stop_times_table=RAIL_TRIP_STOP_TIMES,
    )


def build_trip_matches(
    connection: duckdb.DuckDBPyConnection,
    files: InputFiles,
    inputs: MatchInputs,
    source: MatchSource,
) -> MatchCounts:
    """Create the source's match and stop time tables from its spans and the positions."""
    _create_positions(connection, inputs.positions)
    connection.execute(f"CREATE TABLE {_SPANS} AS {source.spans}")
    connection.execute(f"CREATE TABLE {_TIMED_STOPS} AS {source.timed_stops}")
    # A date collected without positions has nothing to look up in the schedule.
    if inputs.version is None or not inputs.positions:
        connection.execute(_votes(source))
        _create_empty_schedule(connection)
    else:
        _vote_in_schedule(connection, files, inputs.version, inputs.service_dates, source)
    connection.execute(_matches(source))
    connection.execute(_stop_times(source))
    counts = _counts(connection, source)
    for table in (
        _SPANS,
        _TIMED_STOPS,
        _VOTES,
        _TRIPS,
        _STOP_ROWS,
        _DESTINATIONS,
        GTFSRT_TRIP_POSITIONS,
    ):
        connection.execute(f"DROP TABLE {table}")
    return counts


def _create_positions(
    connection: duckdb.DuckDBPyConnection, positions: Sequence[CompactedFile]
) -> None:
    if not positions:
        connection.execute(
            f"CREATE TABLE {GTFSRT_TRIP_POSITIONS} (vehicle_id VARCHAR, "
            "timestamp_utc TIMESTAMP WITH TIME ZONE, trip_trip_id VARCHAR, "
            "trip_route_id VARCHAR, trip_start_date VARCHAR, trip_start_time VARCHAR, "
            "by_short_number BOOLEAN)"
        )
        return
    # Paths are quoted literals and names constants, so nothing is injected.
    sources = " UNION ALL ".join(
        f"SELECT {_POSITION_COLUMNS} FROM read_parquet({quote(str(file.path))})"  # noqa: S608
        for file in positions
    )
    connection.execute(
        f"CREATE TABLE {GTFSRT_TRIP_POSITIONS} AS "  # noqa: S608
        f"SELECT DISTINCT *, false AS by_short_number FROM ({sources}) "
        "WHERE trip_trip_id IS NOT NULL AND timestamp_utc IS NOT NULL"
    )


def _create_empty_schedule(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute(f"CREATE TABLE {_TRIPS} (trip_id VARCHAR, route_id VARCHAR)")
    connection.execute(
        f"CREATE TABLE {_STOP_ROWS} (trip_id VARCHAR, stop_id VARCHAR, "
        "stop_sequence INTEGER, arrival_seconds INTEGER, departure_seconds INTEGER)"
    )
    connection.execute(f"CREATE TABLE {_DESTINATIONS} (trip_id VARCHAR, destination VARCHAR)")


def _vote_in_schedule(
    connection: duckdb.DuckDBPyConnection,
    files: InputFiles,
    version: str,
    service_dates: Path,
    source: MatchSource,
) -> None:
    """Create the votes, and the GTFS trips, stop times and destinations of the trips most named."""
    trips = files.gtfs_table(version, "trips", ("route_id", *TRIP_NAME_COLUMNS))
    stop_times = files.gtfs_table(
        version,
        "stop_times",
        (
            "trip_id",
            "stop_id",
            "stop_sequence",
            "arrival_time",
            "departure_time",
            "stop_headsign",
        ),
    )
    # Short numbers become IDs before the count, so a trip named both ways is counted once.
    resolve_short_names(connection, version, service_dates, trips, stop_times)
    connection.execute(_votes(source))
    connection.execute(_CREATE_TRIPS.format(source=quote(str(trips))))
    connection.execute(_CREATE_STOP_ROWS.format(source=quote(str(stop_times))))
    connection.execute(_CREATE_DESTINATIONS.format(source=quote(str(stop_times))))
    trips.unlink()
    stop_times.unlink()


def _counts(connection: duckdb.DuckDBPyConnection, source: MatchSource) -> MatchCounts:
    row = connection.execute(_count(source)).fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no counts of matched trips")
    return MatchCounts(*row)


_POSITION_COLUMNS = (
    "vehicle_id, timestamp_utc, trip_trip_id, trip_route_id, trip_start_date, trip_start_time"
)
_SPANS = "trip_spans"
_TIMED_STOPS = "trip_timed_stops"
_VOTES = "trip_votes"
_TRIPS = "gtfs_named_trips"
_STOP_ROWS = "gtfs_named_stop_times"
_DESTINATIONS = "gtfs_named_destinations"

# Every query below is built from constants, and each source is a quoted
# literal, so nothing is injected.


def _votes(source: MatchSource) -> str:
    """How many of each trip's positions name each GTFS trip, keeping the most named.

    Each kept row also holds how many positions named the runner-up.
    """
    keys = ", ".join(f"s.{key}" for key in source.keys)
    partition = ", ".join(source.keys)
    return f"""
CREATE TABLE {_VOTES} AS
WITH counted AS (
    SELECT {keys}, p.trip_trip_id AS trip_id, p.trip_start_date AS start_date,
        min(p.trip_start_time) AS start_time, count(*) AS positions,
        bool_or(p.by_short_number) AS by_short_number
    FROM {_SPANS} s
    JOIN {GTFSRT_TRIP_POSITIONS} p
        ON {source.same_vehicle} AND p.timestamp_utc BETWEEN s.first_time AND s.last_time
    GROUP BY ALL
),
ranked AS (
    SELECT *, row_number() OVER trip AS place, lead(positions) OVER trip AS runner_up
    FROM counted
    WINDOW trip AS (PARTITION BY {partition} ORDER BY positions DESC, trip_id, start_date)
)
SELECT * EXCLUDE (place) FROM ranked WHERE place = 1
"""  # noqa: S608


_CREATE_TRIPS = (
    f"CREATE TABLE {_TRIPS} AS "  # noqa: S608
    "SELECT DISTINCT trip_id, route_id FROM read_parquet({source}) "
    f"WHERE trip_id IN (SELECT trip_id FROM {_VOTES})"
)

_CREATE_STOP_ROWS = (
    f"CREATE TABLE {_STOP_ROWS} AS "  # noqa: S608
    "SELECT trip_id, stop_id, TRY_CAST(stop_sequence AS INTEGER) AS stop_sequence, "
    f"{gtfs_seconds('arrival_time')} AS arrival_seconds, "
    f"{gtfs_seconds('departure_time')} AS departure_seconds "
    "FROM read_parquet({source}) "
    f"WHERE trip_id IN (SELECT trip_id FROM {_TRIPS})"
)

# The largest stop_sequence is taken among the rows with a sign, since arg_max skips nulls.
_CREATE_DESTINATIONS = (
    f"CREATE TABLE {_DESTINATIONS} AS "  # noqa: S608
    "SELECT trip_id, arg_max(nullif(trim(stop_headsign), ''), "
    "TRY_CAST(stop_sequence AS INTEGER)) AS destination "
    "FROM read_parquet({source}) "
    f"WHERE trip_id IN (SELECT trip_id FROM {_TRIPS}) "
    "GROUP BY trip_id"
)


def _matches(source: MatchSource) -> str:
    """Each trip's GTFS trip with its date, scheduled start and destination, or why it has none."""
    keys = ", ".join(source.keys)
    span_keys = ", ".join(f"s.{key}" for key in source.keys)
    stop_keys = ", ".join(f"ts.{key}" for key in source.keys)
    return f"""
CREATE TABLE {source.matches_table} AS
WITH shared AS (
    SELECT {stop_keys}, count(*) AS timed_stops,
        count(*) FILTER (WHERE r.stop_id IS NOT NULL) AS shared_stops
    FROM {_TIMED_STOPS} ts
    JOIN {_VOTES} v USING ({keys})
    LEFT JOIN (SELECT DISTINCT trip_id, stop_id FROM {_STOP_ROWS}) r
        ON r.trip_id = v.trip_id AND r.stop_id = ts.stop_id
    GROUP BY ALL
),
firsts AS (
    SELECT trip_id,
        arg_min(coalesce(departure_seconds, arrival_seconds), stop_sequence) AS first_seconds
    FROM {_STOP_ROWS}
    WHERE stop_sequence IS NOT NULL
    GROUP BY trip_id
),
checked AS (
    SELECT {span_keys}, v.trip_id, v.start_date, v.start_time, v.by_short_number, f.first_seconds,
        CASE
            WHEN v.trip_id IS NULL THEN '{NO_POSITION}'
            WHEN v.positions = v.runner_up THEN '{TIE}'
            WHEN t.trip_id IS NULL THEN '{NOT_IN_SCHEDULE}'
            WHEN t.route_id IS DISTINCT FROM s.route_id THEN '{OTHER_ROUTE}'
            WHEN 2 * coalesce(h.shared_stops, 0) < coalesce(h.timed_stops, 0)
                THEN '{FEW_SHARED_STOPS}'
        END AS unmatched_reason
    FROM {_SPANS} s
    LEFT JOIN {_VOTES} v USING ({keys})
    LEFT JOIN shared h USING ({keys})
    LEFT JOIN {_TRIPS} t ON t.trip_id = v.trip_id
    LEFT JOIN firsts f ON f.trip_id = v.trip_id
),
dated AS (
    SELECT *, CASE WHEN unmatched_reason IS NULL THEN
        {gtfs_service_date("start_date", "start_time", "first_seconds")}
    END AS gtfs_date
    FROM checked
)
SELECT {keys}, unmatched_reason,
    unmatched_reason IS NULL AND by_short_number AS by_short_number,
    CASE WHEN unmatched_reason IS NULL THEN c.trip_id END AS trip_id, gtfs_date,
    {gtfs_day_start("gtfs_date")} + to_seconds(first_seconds) AS scheduled_start,
    CASE WHEN unmatched_reason IS NULL THEN e.destination END AS destination
FROM dated c
LEFT JOIN {_DESTINATIONS} e ON e.trip_id = c.trip_id
"""  # noqa: S608


def _stop_times(source: MatchSource) -> str:
    """The scheduled instants of every stop time of each matched trip on its date."""
    return f"""
CREATE TABLE {source.stop_times_table} AS
WITH dated AS (
    SELECT DISTINCT trip_id, gtfs_date FROM {source.matches_table}
    WHERE trip_id IS NOT NULL AND gtfs_date IS NOT NULL
)
SELECT d.trip_id, d.gtfs_date, r.stop_id, r.stop_sequence,
    {gtfs_day_start("d.gtfs_date")} + to_seconds(r.arrival_seconds) AS scheduled_arrival,
    {gtfs_day_start("d.gtfs_date")} + to_seconds(r.departure_seconds) AS scheduled_departure
FROM dated d
JOIN {_STOP_ROWS} r USING (trip_id)
"""  # noqa: S608


def _count(source: MatchSource) -> str:
    return f"""
SELECT count(*), count(*) FILTER (WHERE unmatched_reason IS NULL),
    count(*) FILTER (WHERE by_short_number),
    count(*) FILTER (WHERE unmatched_reason = '{NO_POSITION}'),
    count(*) FILTER (WHERE unmatched_reason = '{TIE}'),
    count(*) FILTER (WHERE unmatched_reason = '{NOT_IN_SCHEDULE}'),
    count(*) FILTER (WHERE unmatched_reason = '{OTHER_ROUTE}'),
    count(*) FILTER (WHERE unmatched_reason = '{FEW_SHARED_STOPS}')
FROM {source.matches_table}
"""  # noqa: S608
