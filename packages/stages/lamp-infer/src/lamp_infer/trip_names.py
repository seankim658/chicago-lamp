"""The GTFS trips that GTFS-Realtime positions name by a short number instead of a trip ID.

CTA's feed names a trip by its trip_id, but at times by its schd_trip_id, a
shorter number the schedule also gives each trip. A name that is no trip_id of
the GTFS version is looked up as a short number. A version can hold two trips
with one number, such as from the timetables before and after a schedule
change, so the number means the one trip that runs on the date the feed gives.
When no trip or several trips do, the name is left as it is and matches
nothing, since choosing one would be a guess.
"""

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import duckdb
from lamp_duck import quote

from .gtfs_times import gtfs_seconds, gtfs_service_date
from .schedule import scheduled_day
from .tables import GTFSRT_TRIP_POSITIONS

# The trips columns the lookup reads.
TRIP_NAME_COLUMNS = ("trip_id", "service_id", "schd_trip_id")


def resolve_short_names(
    connection: duckdb.DuckDBPyConnection,
    version: str,
    service_dates: Path,
    trips: Path,
    stop_times: Path,
) -> None:
    """Replace each short number in the positions table with the trip_id it means.

    A position whose name was replaced is marked as named by a short number.
    """
    connection.execute(
        _CREATE_CANDIDATES.format(trips=quote(str(trips)), stop_times=quote(str(stop_times)))
    )
    rows = connection.execute(
        f"SELECT DISTINCT gtfs_date FROM {_CANDIDATES} WHERE gtfs_date IS NOT NULL"  # noqa: S608
    ).fetchall()
    _create_running_services(connection, version, service_dates, [row[0] for row in rows])
    connection.execute(_RENAME_POSITIONS)
    for table in (_CANDIDATES, _RUNNING):
        connection.execute(f"DROP TABLE {table}")


def _create_running_services(
    connection: duckdb.DuckDBPyConnection, version: str, service_dates: Path, days: Sequence[date]
) -> None:
    """Create the table of the version's services that run on each date.

    A date that uses another version has none, since its services aren't this version's.
    """
    connection.execute(f"CREATE TABLE {_RUNNING} (gtfs_date DATE, service_id VARCHAR)")
    for day in days:
        running = scheduled_day(connection, service_dates, day)
        if running is not None and running.static_version == version:
            # The table name is a constant, and values are parameters.
            connection.execute(
                f"INSERT INTO {_RUNNING} SELECT ?, unnest(?)",
                [day, list(running.service_ids)],
            )


_CANDIDATES = "short_name_candidates"
_RUNNING = "short_name_services"

# Every query below is built from constants, and each source is a quoted
# literal, so nothing is injected.

# Each trip a name could mean as a short number, with the date the schedule would run it on.
_CREATE_CANDIDATES = f"""
CREATE TABLE {_CANDIDATES} AS
WITH named AS (
    SELECT DISTINCT trip_trip_id AS name, trip_start_date AS start_date,
        trip_start_time AS start_time
    FROM {GTFSRT_TRIP_POSITIONS} p
    WHERE NOT EXISTS (
        SELECT 1 FROM read_parquet({{trips}}) t WHERE t.trip_id = p.trip_trip_id)
),
meant AS (
    SELECT DISTINCT n.name, n.start_date, n.start_time, t.trip_id, t.service_id
    FROM named n JOIN read_parquet({{trips}}) t ON t.schd_trip_id = n.name
),
firsts AS (
    SELECT trip_id, arg_min(
        coalesce({gtfs_seconds("departure_time")}, {gtfs_seconds("arrival_time")}),
        TRY_CAST(stop_sequence AS INTEGER)) AS first_seconds
    FROM read_parquet({{stop_times}})
    WHERE trip_id IN (SELECT trip_id FROM meant)
        AND TRY_CAST(stop_sequence AS INTEGER) IS NOT NULL
    GROUP BY trip_id
)
SELECT m.*, {gtfs_service_date("m.start_date", "m.start_time", "f.first_seconds")} AS gtfs_date
FROM meant m LEFT JOIN firsts f USING (trip_id)
"""  # noqa: S608

_RENAME_POSITIONS = f"""
UPDATE {GTFSRT_TRIP_POSITIONS} AS p
SET trip_trip_id = one.trip_id, by_short_number = true
FROM (
    SELECT c.name, c.start_date, c.start_time, any_value(c.trip_id) AS trip_id
    FROM {_CANDIDATES} c JOIN {_RUNNING} r USING (gtfs_date, service_id)
    GROUP BY c.name, c.start_date, c.start_time
    HAVING count(DISTINCT c.trip_id) = 1
) one
WHERE p.trip_trip_id = one.name AND p.trip_start_date = one.start_date
    AND p.trip_start_time IS NOT DISTINCT FROM one.start_time
"""  # noqa: S608
