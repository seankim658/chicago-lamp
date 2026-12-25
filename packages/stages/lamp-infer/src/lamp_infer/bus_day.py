"""A service date's bus inputs, gathered into the tables every bus output reads.

The pings come from the date's own collection date and the next one, so a
trip past midnight is whole. A date no GTFS version has service on is still
inferred, since its observed times stand without a schedule. Each journey is
matched to its GTFS trip by the GTFS-Realtime positions of its bus.
"""

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
from lamp_schemas import Mode
from lamp_storage import Store

from .crossings import CrossingCounts, build_stop_crossings
from .day import WorkArea
from .gtfs_ids import GtfsIdCounts, load_gtfs_ids
from .headways import HeadwayCounts, build_headways
from .inputs import BusInputs, InputFiles, create_ping_view
from .journeys import JourneyCounts, build_segment_journeys
from .patterns import PatternCounts, find_segment_patterns
from .schedule import static_version
from .scheduled_headways import (
    BUS_SCHEDULED,
    ScheduledHeadwayCounts,
    add_scheduled_headways,
    log_scheduled_headways,
)
from .tables import BUS_PINGS
from .trip_matches import BUS_MATCHING, MatchCounts, MatchInputs, build_trip_matches
from .trips import TripPingCounts, build_trip_pings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GatheredBusDay:
    """A service date's bus inputs in a work folder, with a DuckDB connection that can read them."""

    day: date
    folder: Path
    bus: BusInputs
    static_version: str | None
    gtfs_ids: GtfsIdCounts
    trip_pings: TripPingCounts
    patterns: PatternCounts
    journeys: JourneyCounts
    crossings: CrossingCounts
    headways: HeadwayCounts
    matches: MatchCounts
    scheduled_headways: ScheduledHeadwayCounts
    connection: duckdb.DuckDBPyConnection


class BusGathering:
    def __init__(self, store: Store) -> None:
        self._store = store

    @property
    def mode(self) -> str:
        return Mode.BUS.value

    def gather(self, area: WorkArea) -> GatheredBusDay:
        connection, day = area.connection, area.day
        files = InputFiles(self._store, connection, area.folder)
        bus = files.bus(day)
        version = static_version(connection, bus.service_dates, day)
        gtfs_ids = load_gtfs_ids(connection, files, version)
        create_ping_view(connection, BUS_PINGS, bus.ping_files)
        # Each step reads the tables the steps before it built.
        trip_pings = build_trip_pings(connection, day)
        patterns = find_segment_patterns(connection, files)
        journeys = build_segment_journeys(connection)
        crossings = build_stop_crossings(connection)
        headways = build_headways(connection, day)
        matches = build_trip_matches(
            connection,
            files,
            MatchInputs(version, bus.service_dates, bus.position_files),
            BUS_MATCHING,
        )
        scheduled_headways = add_scheduled_headways(
            connection, files, bus.service_dates, day, BUS_SCHEDULED
        )
        gathered = GatheredBusDay(
            day,
            area.folder,
            bus,
            version,
            gtfs_ids,
            trip_pings,
            patterns,
            journeys,
            crossings,
            headways,
            matches,
            scheduled_headways,
            connection,
        )
        _log_gathered(gathered)
        return gathered


def _log_gathered(gathered: GatheredBusDay) -> None:
    day = gathered.day
    _log_schedule(gathered)
    trips = gathered.trip_pings
    logger.info(
        "service date %s: %d bus pings in trips, %d behind where their trip had reached, "
        "%d with no trip",
        day,
        trips.kept,
        trips.behind,
        trips.without_trip,
    )
    patterns = gathered.patterns
    logger.info(
        "service date %s: %d trip segments, %d with no pattern definition, "
        "%d stops with no ID or distance, %d pattern dates read, GTFS version %s",
        day,
        patterns.segments,
        patterns.without_definition,
        patterns.stops_without_place,
        patterns.dates_read,
        gathered.static_version,
    )
    journeys = gathered.journeys
    logger.info(
        "service date %s: %d bus journeys, with new ones at %d route changes, "
        "%d returns to service, %d restarts, %d direction changes "
        "and %d pattern changes of unknown direction",
        day,
        journeys.journeys,
        trips.route_changes,
        trips.out_of_service,
        trips.restarts,
        journeys.direction_changes,
        journeys.unknown_directions,
    )
    crossings = gathered.crossings
    logger.info(
        "service date %s: %d stops passed, %d observed, %d interpolated, "
        "%d between pings too far apart, %d between pings further apart than a bus can go, "
        "%d with no ping short of the stop, "
        "%d pings near a stop's distance turned away as too far from its position or unknown",
        day,
        crossings.stops,
        crossings.observed,
        crossings.interpolated,
        crossings.too_far_apart,
        crossings.too_fast,
        crossings.unbracketed,
        crossings.away_from_stop,
    )
    headways = gathered.headways
    logger.info(
        "service date %s: %d bus departures, %d with a headway, %d with no route or direction, "
        "%d first at their stop, %d with a bus of unknown time or direction possibly between "
        "and %d with a bus of another service date possibly between",
        day,
        headways.departures,
        headways.headways,
        headways.without_direction,
        headways.first_at_stop,
        headways.unseen_bus_between,
        headways.other_service_date_between,
    )
    matches = gathered.matches
    logger.info(
        "service date %s: %d of %d bus journeys matched to a GTFS trip from %d vehicle "
        "position files, %d of them by a short number, "
        "%d with no position naming a trip, %d with two trips named equally, "
        "%d naming a trip the GTFS version lacks, %d naming a trip of "
        "another route and %d naming a trip that has fewer than half of their timed stops",
        day,
        matches.matched,
        matches.trips,
        len(gathered.bus.position_files),
        matches.by_short_number,
        matches.no_position,
        matches.tie,
        matches.not_in_schedule,
        matches.other_route,
        matches.few_shared_stops,
    )
    log_scheduled_headways(day, Mode.BUS, gathered.scheduled_headways)


def _log_schedule(gathered: GatheredBusDay) -> None:
    if gathered.static_version is None:
        logger.warning(
            "service date %s has no GTFS version, so its events will have no GTFS IDs "
            "or schedule columns",
            gathered.day,
        )
        return
    ids = gathered.gtfs_ids
    logger.info(
        "service date %s: GTFS version %s has %d bus routes, %d stops and "
        "%d bus route directions, and %d route directions with no single direction_id",
        gathered.day,
        gathered.static_version,
        ids.bus_routes,
        ids.stops,
        ids.bus_directions,
        ids.ambiguous_directions,
    )
