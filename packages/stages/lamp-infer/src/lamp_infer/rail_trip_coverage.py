"""The rail trip coverage file of a service date, its scheduled trips and how many were seen.

A rail service date runs from midnight to midnight, as the schedule's does. A
trip that starts just after midnight, on a train first seen just before it,
belongs to the date before and so counts as not seen here.

The Yellow Line is left out. Train Tracker drops its trains before they
arrive, so nearly every one of its trips would count as not seen.
"""

from lamp_duck import quote
from lamp_schemas import Mode
from lamp_storage import Store

from .day import Written
from .rail_day import GatheredRailDay
from .rail_gtfs import RAIL_ROUTE_TYPE
from .tables import RAIL_STATION_ARRIVALS, RAIL_TRIP_MATCHES
from .trip_coverage import CoverageDay, CoverageSource, TripCoverageWriter

YELLOW_LINE = "Y"

# The names and the route are constants, so nothing is injected.
_JOURNEYS = f"""
SELECT m.trip_id, m.gtfs_date, count(a.arrival_dt) AS timed_stops
FROM {RAIL_TRIP_MATCHES} m
JOIN {RAIL_STATION_ARRIVALS} a USING (trip_key)
WHERE m.trip_id IS NOT NULL AND a.route_id <> {quote(YELLOW_LINE)}
GROUP BY m.trip_key, m.trip_id, m.gtfs_date
"""  # noqa: S608

RAIL_COVERAGE = CoverageSource(
    mode=Mode.RAIL,
    route_type=RAIL_ROUTE_TYPE,
    day_start_hour=0,
    journeys=_JOURNEYS,
    left_out_route=YELLOW_LINE,
)


class RailTripCoverageOutput:
    def __init__(self, store: Store, pipeline_version: str) -> None:
        self._writer = TripCoverageWriter(store, RAIL_COVERAGE, pipeline_version)

    @property
    def name(self) -> str:
        return "rail trip coverage"

    def write(self, gathered: GatheredRailDay) -> Written:
        return self._writer.write(
            CoverageDay(
                day=gathered.day,
                folder=gathered.folder,
                service_dates=gathered.rail.service_dates,
                static_version=gathered.static_version,
                connection=gathered.connection,
            )
        )
