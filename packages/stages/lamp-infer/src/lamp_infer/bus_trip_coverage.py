"""The bus trip coverage file of a service date, its scheduled trips and how many were seen.

Bus Tracker's service date runs from about 3 a.m. to 3 a.m. the next day,
while the schedule's starts at midnight, so the date takes the trips of the
next date's schedule that start before 3 a.m. A trip CTA dates by Bus
Tracker's service day is matched on the date the schedule runs it.
"""

from lamp_schemas import Mode
from lamp_storage import Store

from .bus_day import GatheredBusDay
from .day import Written
from .gtfs_ids import BUS_ROUTE_TYPE
from .tables import BUS_JOURNEY_TRIPS, BUS_SEGMENT_JOURNEYS, BUS_STOP_CROSSINGS
from .trip_coverage import CoverageDay, CoverageSource, TripCoverageWriter

# Where Bus Tracker's service date begins and ends, in hours after midnight.
DAY_START_HOUR = 3

# The table names are constants, so nothing is injected.
_JOURNEYS = f"""
WITH timed AS (
    SELECT x.tatripid, x.vid, u.journey_start,
        count(coalesce(x.arrival_dt, x.departure_dt)) AS timed_stops
    FROM {BUS_STOP_CROSSINGS} x
    JOIN {BUS_SEGMENT_JOURNEYS} u USING (tatripid, vid, segment)
    GROUP BY x.tatripid, x.vid, u.journey_start
)
SELECT m.trip_id, m.gtfs_date, t.timed_stops
FROM {BUS_JOURNEY_TRIPS} m
JOIN timed t USING (tatripid, vid, journey_start)
WHERE m.trip_id IS NOT NULL
"""  # noqa: S608

BUS_COVERAGE = CoverageSource(
    mode=Mode.BUS,
    route_type=BUS_ROUTE_TYPE,
    day_start_hour=DAY_START_HOUR,
    journeys=_JOURNEYS,
)


class BusTripCoverageOutput:
    def __init__(self, store: Store, pipeline_version: str) -> None:
        self._writer = TripCoverageWriter(store, BUS_COVERAGE, pipeline_version)

    @property
    def name(self) -> str:
        return "bus trip coverage"

    def write(self, gathered: GatheredBusDay) -> Written:
        return self._writer.write(
            CoverageDay(
                day=gathered.day,
                folder=gathered.folder,
                service_dates=gathered.bus.service_dates,
                static_version=gathered.static_version,
                connection=gathered.connection,
            )
        )
