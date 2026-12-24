"""The rail trip coverage file of a service date, its scheduled trips and how many were seen.

A rail service date runs from midnight to midnight, as the schedule's does. An
observed trip is filed under the date its train was first seen, so a late
train of the evening's last trips is filed under the next date. The next
date's trains are matched here too, against the date's own GTFS version, and
one that ran a trip of the date counts it like any train of the date.

A trip that starts just after midnight, on a train first seen just before it,
belongs to the date before and so counts as not seen here.

The Yellow Line is left out. Train Tracker drops its trains before they
arrive, so nearly every one of its trips would count as not seen.
"""

import logging
from dataclasses import replace
from datetime import timedelta

import duckdb
from lamp_duck import quote
from lamp_schemas import Mode
from lamp_storage import Store

from .day import Written
from .inputs import InputFiles
from .rail_day import GatheredRailDay
from .rail_gtfs import RAIL_ROUTE_TYPE
from .tables import (
    NEXT_RAIL_TRIP_MATCHES,
    NEXT_RAIL_TRIP_STOP_TIMES,
    RAIL_STATION_ARRIVALS,
    RAIL_TRIP_MATCHES,
)
from .trip_coverage import MIN_TIMED_STOPS, CoverageDay, CoverageSource, TripCoverageWriter
from .trip_matches import MatchInputs, build_trip_matches, rail_matching

logger = logging.getLogger(__name__)

YELLOW_LINE = "Y"

# The names and the route are constants, so nothing is injected.
_DATE_JOURNEYS = f"""
SELECT m.trip_id, m.gtfs_date, count(a.arrival_dt) AS timed_stops
FROM {RAIL_TRIP_MATCHES} m
JOIN {RAIL_STATION_ARRIVALS} a USING (trip_key)
WHERE m.trip_id IS NOT NULL AND a.route_id <> {quote(YELLOW_LINE)}
GROUP BY m.trip_key, m.trip_id, m.gtfs_date
"""  # noqa: S608

# The next date's trains that ran a trip of an earlier date.
_NEXT_DATE_JOURNEYS = f"""
SELECT m.trip_id, m.gtfs_date, count(a.arrival_dt) AS timed_stops
FROM {NEXT_RAIL_TRIP_MATCHES} m
JOIN {RAIL_STATION_ARRIVALS} a USING (trip_key)
WHERE m.gtfs_date < a.service_date AND a.route_id <> {quote(YELLOW_LINE)}
GROUP BY m.trip_key, m.trip_id, m.gtfs_date
"""  # noqa: S608

_COUNT_FIRST_SEEN_AFTER_MIDNIGHT = f"""
SELECT count(DISTINCT trip_id) FROM ({_NEXT_DATE_JOURNEYS})
WHERE gtfs_date = ? AND timed_stops >= {MIN_TIMED_STOPS}
"""  # noqa: S608

RAIL_COVERAGE = CoverageSource(
    mode=Mode.RAIL,
    route_type=RAIL_ROUTE_TYPE,
    day_start_hour=0,
    journeys=f"{_DATE_JOURNEYS} UNION ALL {_NEXT_DATE_JOURNEYS}",
    left_out_route=YELLOW_LINE,
)


class RailTripCoverageOutput:
    def __init__(self, store: Store, pipeline_version: str) -> None:
        self._store = store
        self._writer = TripCoverageWriter(store, RAIL_COVERAGE, pipeline_version)

    @property
    def name(self) -> str:
        return "rail trip coverage"

    def write(self, gathered: GatheredRailDay) -> Written:
        self._match_next_date(gathered)
        _log_first_seen_after_midnight(gathered)
        return self._writer.write(
            CoverageDay(
                day=gathered.day,
                folder=gathered.folder,
                service_dates=gathered.rail.service_dates,
                static_version=gathered.static_version,
                connection=gathered.connection,
            )
        )

    def _match_next_date(self, gathered: GatheredRailDay) -> None:
        """Match the next date's trips in tables of their own, leaving the date's as they are."""
        source = replace(
            rail_matching(gathered.day + timedelta(days=1)),
            matches_table=NEXT_RAIL_TRIP_MATCHES,
            stop_times_table=NEXT_RAIL_TRIP_STOP_TIMES,
        )
        build_trip_matches(
            gathered.connection,
            InputFiles(self._store, gathered.connection, gathered.folder),
            MatchInputs(
                gathered.static_version,
                gathered.rail.service_dates,
                gathered.rail.position_files,
            ),
            source,
        )


def _log_first_seen_after_midnight(gathered: GatheredRailDay) -> None:
    row = gathered.connection.execute(_COUNT_FIRST_SEEN_AFTER_MIDNIGHT, [gathered.day]).fetchone()
    if row is None:
        raise duckdb.Error("DuckDB returned no count of trains first seen after midnight")
    logger.info(
        "service date %s: %d of its trips matched to trains first seen after midnight",
        gathered.day,
        row[0],
    )
