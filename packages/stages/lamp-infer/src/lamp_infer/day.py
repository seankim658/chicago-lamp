"""One service date's inference, which gathers the date's inputs once and writes each output.

Inputs that can't be gathered stop the whole date, leaving its earlier outputs
in place. After that each output stands alone, so one that fails leaves the
others written and its own earlier file in place. A date no GTFS version has
service on is still inferred, since its observed times stand without a
schedule.
"""

import logging
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

import duckdb
from lamp_duck import connect, quote
from lamp_storage import StorageError, Store

from .crossings import CrossingCounts, build_stop_crossings
from .gtfs_ids import GtfsIdCounts, load_gtfs_ids
from .headways import HeadwayCounts, build_headways
from .inputs import BusInputs, InputFiles, InvalidInputError, MissingInputError
from .invariants import BrokenInvariantError
from .journeys import JourneyCounts, build_segment_journeys
from .patterns import PatternCounts, find_segment_patterns
from .schedule import static_version
from .settings import DEFAULT_MEMORY_LIMIT_MB
from .tables import BUS_PINGS
from .trips import TripPingCounts, build_trip_pings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Workspace:
    """Where a date's temporary files go, and how much memory DuckDB uses before spilling there."""

    folder: Path
    memory_limit_mb: int = DEFAULT_MEMORY_LIMIT_MB


@dataclass(frozen=True)
class GatheredServiceDay:
    """A service date's inputs in a work folder, with a DuckDB connection that can read them."""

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
    connection: duckdb.DuckDBPyConnection


@dataclass(frozen=True)
class Written:
    key: str
    rows: int


class Output(Protocol):
    """One file inference writes for each service date, replacing any earlier one."""

    @property
    def name(self) -> str: ...

    def write(self, gathered: GatheredServiceDay) -> Written: ...


# What a failing date or output raises. Anything else is a bug and stops the run.
INFERENCE_ERRORS = (
    MissingInputError,
    InvalidInputError,
    BrokenInvariantError,
    StorageError,
    duckdb.Error,
    OSError,
)


class DayInference:
    def __init__(self, store: Store, workspace: Workspace, outputs: Sequence[Output]) -> None:
        self._store = store
        self._workspace = workspace
        self._outputs = tuple(outputs)

    def infer(self, day: date) -> bool:
        """Write every output of the service date, and return whether all of them were written."""
        with TemporaryDirectory(dir=self._workspace.folder) as folder:
            limit = self._workspace.memory_limit_mb
            with closing(connect(Path(folder), limit)) as connection:
                try:
                    gathered = self._gather(day, Path(folder), connection)
                except INFERENCE_ERRORS as error:
                    logger.error("could not infer service date %s: %s", day, error)
                    return False
                results = [_write(output, gathered) for output in self._outputs]
        return all(results)

    def _gather(
        self, day: date, folder: Path, connection: duckdb.DuckDBPyConnection
    ) -> GatheredServiceDay:
        files = InputFiles(self._store, connection, folder)
        bus = files.bus(day)
        version = static_version(connection, bus.service_dates, day)
        gtfs_ids = load_gtfs_ids(connection, files, version)
        _create_ping_view(connection, bus)
        trip_pings = build_trip_pings(connection, day)
        patterns = find_segment_patterns(connection, files)
        journeys = build_segment_journeys(connection)
        crossings = build_stop_crossings(connection)
        headways = build_headways(connection, day)
        gathered = GatheredServiceDay(
            day,
            folder,
            bus,
            version,
            gtfs_ids,
            trip_pings,
            patterns,
            journeys,
            crossings,
            headways,
            connection,
        )
        _log_gathered(gathered)
        return gathered


def _create_ping_view(connection: duckdb.DuckDBPyConnection, bus: BusInputs) -> None:
    """A view of both ping files, each row with the collection date of the file it came from."""
    # Dates and paths are quoted literals and the view name a constant, so nothing is injected.
    selects = [
        f"SELECT *, DATE {quote(file.collection_date.isoformat())} AS collection_date "  # noqa: S608
        f"FROM read_parquet({quote(str(file.path))})"
        for file in bus.ping_files
    ]
    query = f"CREATE VIEW {BUS_PINGS} AS {' UNION ALL '.join(selects)}"
    connection.execute(query)


def _log_gathered(gathered: GatheredServiceDay) -> None:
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
        "%d with no ping short of the stop",
        day,
        crossings.stops,
        crossings.observed,
        crossings.interpolated,
        crossings.too_far_apart,
        crossings.too_fast,
        crossings.unbracketed,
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


def _log_schedule(gathered: GatheredServiceDay) -> None:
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


def _write(output: Output, gathered: GatheredServiceDay) -> bool:
    try:
        written = output.write(gathered)
    except INFERENCE_ERRORS as error:
        logger.error("could not write %s for service date %s: %s", output.name, gathered.day, error)
        return False
    logger.info("inferred %s: %d rows into %s", gathered.day, written.rows, written.key)
    return True
