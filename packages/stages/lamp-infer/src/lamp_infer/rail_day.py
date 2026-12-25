"""A service date's rail inputs, gathered into the tables every rail output reads.

The pings come from the collection dates before, of and after the service
date. The day after holds the rest of trips past midnight, and the day before
shows which trips were already under way at midnight. A date no GTFS version
has service on is still inferred, since its observed times stand without a
schedule. Each trip is matched to its GTFS trip by the GTFS-Realtime positions
of its run.
"""

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
from lamp_schemas import Mode
from lamp_storage import Store

from .day import WorkArea
from .inputs import InputFiles, RailInputs, create_ping_view
from .rail_arrivals import RailArrivalCounts, build_rail_arrivals
from .rail_gtfs import RailGtfsCounts, load_rail_gtfs_ids
from .rail_headways import RailHeadwayCounts, build_rail_headways
from .rail_trips import RailTripPingCounts, build_rail_trip_pings
from .schedule import static_version
from .scheduled_headways import (
    RAIL_SCHEDULED,
    ScheduledHeadwayCounts,
    add_scheduled_headways,
    log_scheduled_headways,
)
from .tables import RAIL_PINGS
from .trip_matches import MatchCounts, MatchInputs, build_trip_matches, rail_matching

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GatheredRailDay:
    """A service date's rail inputs in a work folder, and a DuckDB connection to read them."""

    day: date
    folder: Path
    rail: RailInputs
    static_version: str | None
    gtfs_ids: RailGtfsCounts
    trip_pings: RailTripPingCounts
    arrivals: RailArrivalCounts
    headways: RailHeadwayCounts
    matches: MatchCounts
    scheduled_headways: ScheduledHeadwayCounts
    connection: duckdb.DuckDBPyConnection


class RailGathering:
    def __init__(self, store: Store) -> None:
        self._store = store

    @property
    def mode(self) -> str:
        return Mode.RAIL.value

    def gather(self, area: WorkArea) -> GatheredRailDay:
        connection, day = area.connection, area.day
        files = InputFiles(self._store, connection, area.folder)
        rail = files.rail(day)
        version = static_version(connection, rail.service_dates, day)
        gtfs_ids = load_rail_gtfs_ids(connection, files, version)
        create_ping_view(connection, RAIL_PINGS, rail.ping_files)
        trip_pings = build_rail_trip_pings(connection, day)
        arrivals = build_rail_arrivals(connection, day)
        headways = build_rail_headways(connection, day)
        matches = build_trip_matches(
            connection,
            files,
            MatchInputs(version, rail.service_dates, rail.position_files),
            rail_matching(day),
        )
        scheduled_headways = add_scheduled_headways(
            connection, files, rail.service_dates, day, RAIL_SCHEDULED
        )
        gathered = GatheredRailDay(
            day,
            area.folder,
            rail,
            version,
            gtfs_ids,
            trip_pings,
            arrivals,
            headways,
            matches,
            scheduled_headways,
            connection,
        )
        _log_gathered(gathered)
        return gathered


def _log_gathered(gathered: GatheredRailDay) -> None:
    _log_pings(gathered)
    _log_schedule(gathered)
    _log_trips(gathered)
    _log_arrivals(gathered)
    _log_headways(gathered)
    _log_matches(gathered)
    log_scheduled_headways(gathered.day, Mode.RAIL, gathered.scheduled_headways)


def _log_pings(gathered: GatheredRailDay) -> None:
    # The view name is a constant, so nothing is injected.
    rows = gathered.connection.execute(
        f"SELECT collection_date, count(*) FROM {RAIL_PINGS} GROUP BY collection_date"  # noqa: S608
    ).fetchall()
    found: dict[date, int] = dict(rows)
    counts = ", ".join(
        f"{found.get(file.collection_date, 0)} on {file.collection_date}"
        for file in gathered.rail.ping_files
    )
    logger.info("service date %s: train pings %s", gathered.day, counts)


def _log_schedule(gathered: GatheredRailDay) -> None:
    if gathered.static_version is None:
        logger.warning(
            "service date %s has no GTFS version, so its rail events will have no GTFS IDs",
            gathered.day,
        )
        return
    ids = gathered.gtfs_ids
    logger.info(
        "service date %s: GTFS version %s has %d rail routes, %d platforms, "
        "%d route platforms of one direction, %d used in both directions "
        "and %d route stations",
        gathered.day,
        gathered.static_version,
        ids.routes,
        ids.platforms,
        ids.one_way_platforms,
        ids.two_way_platforms,
        ids.route_stations,
    )


def _log_trips(gathered: GatheredRailDay) -> None:
    trips = gathered.trip_pings
    logger.info(
        "service date %s: %d rail trips holding %d train pings, %d pings in trips of other "
        "service dates and %d without a run or next station. Trips started at %d destination "
        "changes, %d returns to service and %d repeats of a platform the run had left, "
        "and %d destination changes from the Loop stayed within a trip",
        gathered.day,
        trips.trips,
        trips.kept,
        trips.other_dates,
        trips.without_run,
        trips.destination_changes,
        trips.out_of_service,
        trips.repeat_splits,
        trips.loop_changes,
    )


def _log_arrivals(gathered: GatheredRailDay) -> None:
    arrivals = gathered.arrivals
    logger.info(
        "service date %s: %d station arrivals, %d timed, %d between pings too far apart, "
        "%d in a flicker between two stations and %d just before a repeated platform, "
        "with %d repeats of a flicker and "
        "%d at stations the route doesn't stop at left out",
        gathered.day,
        arrivals.arrivals,
        arrivals.timed,
        arrivals.too_far_apart,
        arrivals.flickered,
        arrivals.before_repeat_split,
        arrivals.flicker_repeats,
        arrivals.not_stopped_at,
    )


def _log_headways(gathered: GatheredRailDay) -> None:
    headways = gathered.headways
    logger.info(
        "service date %s: %d of %d timed rail arrivals have a headway. Without one, "
        "%d have no GTFS route or platform, %d are the first at their platform, "
        "%d came over an hour after the train before and "
        "%d may have had another train arrive unseen before them",
        gathered.day,
        headways.headways,
        headways.timed_arrivals,
        headways.without_route_or_platform,
        headways.first_at_platform,
        headways.after_long_gap,
        headways.unseen_train_between,
    )


def _log_matches(gathered: GatheredRailDay) -> None:
    matches = gathered.matches
    logger.info(
        "service date %s: %d of %d rail trips matched to a GTFS trip from %d vehicle "
        "position files, %d of them by a short number, "
        "%d with no position naming a trip, %d with two trips named equally, "
        "%d naming a trip the GTFS version lacks, %d naming a trip of "
        "another route and %d naming a trip that has fewer than half of their timed stops",
        gathered.day,
        matches.matched,
        matches.trips,
        len(gathered.rail.position_files),
        matches.by_short_number,
        matches.no_position,
        matches.tie,
        matches.not_in_schedule,
        matches.other_route,
        matches.few_shared_stops,
    )
