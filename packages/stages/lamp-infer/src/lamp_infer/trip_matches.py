"""Each bus journey's GTFS trip, named by the GTFS-Realtime positions of its bus.

A journey takes the trip that most of its bus's positions name between its
first and last timed stops. A trip is its ID and start date together, since a
trip ID runs on every date of its service. A journey has no trip when no
position falls within it, when two trips are named equally often, when the
date's GTFS version has no trip with the ID, or when that trip runs another
route. The first positions of a journey often still name the trip before, so
a majority, not the first position, decides.

A matched trip's times are read on the date the schedule runs it, its start
date, or the day after when CTA writes its start as 24:00 or later for a trip
the schedule starts before midnight. CTA dates a bus after midnight by Bus
Tracker's service day, while the schedule lists it on the next date.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import duckdb
from lamp_duck import quote

from .gtfs_times import DAY_SECONDS, gtfs_day_start, gtfs_seconds
from .inputs import CompactedFile, InputFiles
from .tables import (
    BUS_JOURNEY_TRIPS,
    BUS_SEGMENT_JOURNEYS,
    BUS_STOP_CROSSINGS,
    BUS_TRIP_STOP_TIMES,
    GTFS_BUS_ROUTES,
    GTFSRT_TRIP_POSITIONS,
)

# Why a journey has no trip, as the journey trip table records it.
NO_POSITION = "no position"
TIE = "tie"
NOT_IN_SCHEDULE = "not in schedule"
OTHER_ROUTE = "other route"


@dataclass(frozen=True)
class MatchCounts:
    """How many journeys were matched to a trip, and why the rest were not."""

    journeys: int
    matched: int
    no_position: int
    tie: int
    not_in_schedule: int
    other_route: int


def build_journey_trips(
    connection: duckdb.DuckDBPyConnection,
    files: InputFiles,
    version: str | None,
    positions: Sequence[CompactedFile],
) -> MatchCounts:
    """Create the journey trip and trip stop time tables from the crossings and positions."""
    _create_positions(connection, positions)
    connection.execute(_CREATE_SPANS)
    connection.execute(_CREATE_VOTES)
    _create_schedule(connection, files, version)
    connection.execute(_CREATE_JOURNEY_TRIPS)
    connection.execute(_CREATE_TRIP_STOP_TIMES)
    counts = _counts(connection)
    for table in (_SPANS, _VOTES, _TRIPS, _STOP_ROWS):
        connection.execute(f"DROP TABLE {table}")
    return counts


def _create_positions(
    connection: duckdb.DuckDBPyConnection, positions: Sequence[CompactedFile]
) -> None:
    if not positions:
        connection.execute(
            f"CREATE TABLE {GTFSRT_TRIP_POSITIONS} (vehicle_id VARCHAR, "
            "timestamp_utc TIMESTAMP WITH TIME ZONE, trip_trip_id VARCHAR, "
            "trip_start_date VARCHAR, trip_start_time VARCHAR)"
        )
        return
    # Paths are quoted literals and names constants, so nothing is injected.
    sources = " UNION ALL ".join(
        f"SELECT {_POSITION_COLUMNS} FROM read_parquet({quote(str(file.path))})"  # noqa: S608
        for file in positions
    )
    connection.execute(
        f"CREATE TABLE {GTFSRT_TRIP_POSITIONS} AS SELECT DISTINCT * FROM ({sources}) "  # noqa: S608
        "WHERE trip_trip_id IS NOT NULL AND timestamp_utc IS NOT NULL"
    )


def _create_schedule(
    connection: duckdb.DuckDBPyConnection, files: InputFiles, version: str | None
) -> None:
    """Create the GTFS trips and stop times of the trips journeys named most.

    Both are empty for a date without a GTFS version.
    """
    if version is None:
        connection.execute(f"CREATE TABLE {_TRIPS} (trip_id VARCHAR, route_id VARCHAR)")
        connection.execute(
            f"CREATE TABLE {_STOP_ROWS} (trip_id VARCHAR, stop_id VARCHAR, "
            "stop_sequence INTEGER, arrival_seconds INTEGER, departure_seconds INTEGER)"
        )
        return
    trips = files.gtfs_table(version, "trips", ("trip_id", "route_id"))
    connection.execute(_CREATE_TRIPS.format(source=quote(str(trips))))
    stop_times = files.gtfs_table(
        version,
        "stop_times",
        ("trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"),
    )
    connection.execute(_CREATE_STOP_ROWS.format(source=quote(str(stop_times))))
    trips.unlink()
    stop_times.unlink()


def _counts(connection: duckdb.DuckDBPyConnection) -> MatchCounts:
    row = connection.execute(_COUNT).fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no counts of matched journeys")
    return MatchCounts(*row)


_POSITION_COLUMNS = "vehicle_id, timestamp_utc, trip_trip_id, trip_start_date, trip_start_time"
_SPANS = "bus_journey_spans"
_VOTES = "bus_journey_votes"
_TRIPS = "gtfs_named_trips"
_STOP_ROWS = "gtfs_named_stop_times"

# Every query below is built from constants, and each source is a quoted
# literal, so nothing is injected.

# Each journey's route and the instants of its first and last timed stops.
_CREATE_SPANS = f"""
CREATE TABLE {_SPANS} AS
SELECT x.tatripid, x.vid, u.journey_start, any_value(x.rt) AS rt,
    min(coalesce(x.arrival_dt, x.departure_dt)) AS first_time,
    max(coalesce(x.departure_dt, x.arrival_dt)) AS last_time
FROM {BUS_STOP_CROSSINGS} x
JOIN {BUS_SEGMENT_JOURNEYS} u USING (tatripid, vid, segment)
GROUP BY x.tatripid, x.vid, u.journey_start
"""  # noqa: S608

# How many of each journey's positions name each trip, and the trip that most
# of them name, with how many named the runner-up.
_CREATE_VOTES = f"""
CREATE TABLE {_VOTES} AS
WITH counted AS (
    SELECT s.tatripid, s.vid, s.journey_start, p.trip_trip_id AS trip_id,
        p.trip_start_date AS start_date, min(p.trip_start_time) AS start_time,
        count(*) AS positions
    FROM {_SPANS} s
    JOIN {GTFSRT_TRIP_POSITIONS} p
        ON p.vehicle_id = s.vid AND p.timestamp_utc BETWEEN s.first_time AND s.last_time
    GROUP BY ALL
),
ranked AS (
    SELECT *, row_number() OVER journey AS place, lead(positions) OVER journey AS runner_up
    FROM counted
    WINDOW journey AS (
        PARTITION BY tatripid, vid, journey_start ORDER BY positions DESC, trip_id, start_date
    )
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

# Each journey's trip, the date its schedule runs it, and why it has none.
_CREATE_JOURNEY_TRIPS = f"""
CREATE TABLE {BUS_JOURNEY_TRIPS} AS
WITH firsts AS (
    SELECT trip_id,
        arg_min(coalesce(departure_seconds, arrival_seconds), stop_sequence) AS first_seconds
    FROM {_STOP_ROWS}
    WHERE stop_sequence IS NOT NULL
    GROUP BY trip_id
),
checked AS (
    SELECT s.tatripid, s.vid, s.journey_start, v.trip_id, v.start_date, v.start_time,
        f.first_seconds,
        CASE
            WHEN v.trip_id IS NULL THEN '{NO_POSITION}'
            WHEN v.positions = v.runner_up THEN '{TIE}'
            WHEN t.trip_id IS NULL THEN '{NOT_IN_SCHEDULE}'
            WHEN t.route_id IS DISTINCT FROM r.route_id THEN '{OTHER_ROUTE}'
        END AS unmatched_reason
    FROM {_SPANS} s
    LEFT JOIN {_VOTES} v USING (tatripid, vid, journey_start)
    LEFT JOIN {_TRIPS} t ON t.trip_id = v.trip_id
    LEFT JOIN {GTFS_BUS_ROUTES} r ON r.route_id = s.rt
    LEFT JOIN firsts f ON f.trip_id = v.trip_id
)
SELECT tatripid, vid, journey_start, unmatched_reason,
    CASE WHEN unmatched_reason IS NULL THEN trip_id END AS trip_id,
    CASE WHEN unmatched_reason IS NULL THEN
        CAST(try_strptime(start_date, '%Y%m%d') AS DATE)
        + CASE WHEN {gtfs_seconds("start_time")} >= {DAY_SECONDS}
            AND first_seconds < {DAY_SECONDS} THEN 1 ELSE 0 END
    END AS gtfs_date
FROM checked
"""  # noqa: S608

# The scheduled instants of every stop time of each matched trip on its date.
_CREATE_TRIP_STOP_TIMES = f"""
CREATE TABLE {BUS_TRIP_STOP_TIMES} AS
WITH dated AS (
    SELECT DISTINCT trip_id, gtfs_date FROM {BUS_JOURNEY_TRIPS}
    WHERE trip_id IS NOT NULL AND gtfs_date IS NOT NULL
)
SELECT d.trip_id, d.gtfs_date, r.stop_id, r.stop_sequence,
    {gtfs_day_start("d.gtfs_date")} + to_seconds(r.arrival_seconds) AS scheduled_arrival,
    {gtfs_day_start("d.gtfs_date")} + to_seconds(r.departure_seconds) AS scheduled_departure
FROM dated d
JOIN {_STOP_ROWS} r USING (trip_id)
"""  # noqa: S608

_COUNT = f"""
SELECT count(*), count(*) FILTER (WHERE unmatched_reason IS NULL),
    count(*) FILTER (WHERE unmatched_reason = '{NO_POSITION}'),
    count(*) FILTER (WHERE unmatched_reason = '{TIE}'),
    count(*) FILTER (WHERE unmatched_reason = '{NOT_IN_SCHEDULE}'),
    count(*) FILTER (WHERE unmatched_reason = '{OTHER_ROUTE}')
FROM {BUS_JOURNEY_TRIPS}
"""  # noqa: S608
