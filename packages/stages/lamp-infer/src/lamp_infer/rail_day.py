"""A service date's rail inputs, gathered into the tables every rail output reads.

The pings come from the collection dates before, of and after the service
date. The day after holds the rest of trips past midnight, and the day before
shows which trips were already under way at midnight. A date no GTFS version
has service on is still inferred, since its observed times stand without a
schedule.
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
from .rail_gtfs import RailGtfsCounts, load_rail_gtfs_ids
from .schedule import static_version
from .tables import RAIL_PINGS

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GatheredRailDay:
    """A service date's rail inputs in a work folder, and a DuckDB connection to read them."""

    day: date
    folder: Path
    rail: RailInputs
    static_version: str | None
    gtfs_ids: RailGtfsCounts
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
        gathered = GatheredRailDay(day, area.folder, rail, version, gtfs_ids, connection)
        _log_gathered(gathered)
        return gathered


def _log_gathered(gathered: GatheredRailDay) -> None:
    _log_pings(gathered)
    _log_schedule(gathered)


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
