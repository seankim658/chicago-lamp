"""The lamp-compact command."""

import argparse
import logging
import resource
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime

from lamp_batch import record_success, run_locked
from lamp_schemas import (
    BUS_PATTERN_TABLE,
    BUS_ROUTE_TABLE,
    BUS_VEHICLE_TABLE,
    GTFSRT_TRIP_UPDATE_TABLE,
    GTFSRT_VEHICLE_POSITION_TABLE,
    TRAIN_POSITION_TABLE,
)
from lamp_storage import Store, configure_storage_logging
from pydantic import ValidationError

from .coverage import CoverageOutput
from .dates import RECENT_DATES, UnfinishedDateError, check_finished, recent_finished_dates
from .day import DayCompactor, Output, Workspace
from .repeats import (
    BUS_PATTERN_REPEATS,
    BUS_ROUTE_REPEATS,
    BUS_VEHICLE_REPEATS,
    GTFSRT_TRIP_UPDATE_REPEATS,
    GTFSRT_VEHICLE_POSITION_REPEATS,
    TRAIN_POSITION_REPEATS,
)
from .settings import CompactSettings
from .table_output import TRIP_UPDATE_POLL_STEP, WIDE_ROW_GROUP_ROWS, TableOutput

logger = logging.getLogger(__name__)

EXIT_FAILED = 1
EXIT_BAD_INPUT = 2


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    return run(arguments.dates)


def run(asked: Sequence[date] | None) -> int:
    """Compact each date, reading settings from the environment and .env.

    The run holds the batch lock, if one is set, while it compacts. One date
    failing doesn't stop the others. A run of the recent dates that
    writes every output records its success in the state file. A run of chosen
    dates never does, since redoing older dates says nothing about the recent ones.
    """
    days = _chosen_dates(asked, utc_now())
    if days is None:
        return EXIT_BAD_INPUT
    try:
        settings = CompactSettings()
    except ValidationError as error:
        sys.stderr.write(f"lamp-compact: the settings are not valid\n{error}\n")
        return EXIT_BAD_INPUT
    configure_storage_logging(settings.secrets())
    return run_locked(
        settings.lamp_batch_lock_file,
        lambda: _compact(settings, days, recent=not asked),
        EXIT_BAD_INPUT,
    )


def _compact(settings: CompactSettings, days: Sequence[date], recent: bool) -> int:
    store = settings.private_store()
    workspace = Workspace(settings.lamp_compact_work_dir, settings.lamp_compact_memory_limit_mb)
    compactor = DayCompactor(store, workspace, outputs(store))
    results = [compactor.compact(day) for day in days]
    logger.info("held at most %d MB of memory", _peak_memory_mb())
    if not all(results):
        return EXIT_FAILED
    if not recent:
        return 0
    return _record_success(settings, days)


def _record_success(settings: CompactSettings, days: Sequence[date]) -> int:
    path = settings.lamp_compact_state_file
    try:
        record_success(path, days, utc_now())
    except OSError as error:
        logger.error("compacted every date, but could not record it in %s: %s", path, error)
        return EXIT_FAILED
    return 0


def _peak_memory_mb() -> int:
    """The most memory the process has held, DuckDB's included, since it runs in the process."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux counts in kilobytes and macOS in bytes.
    if sys.platform == "darwin":
        return peak // (1024 * 1024)
    return peak // 1024


def outputs(store: Store) -> list[Output]:
    """Every file compaction writes for a date."""
    return [
        CoverageOutput(store),
        TableOutput(store, BUS_VEHICLE_TABLE, BUS_VEHICLE_REPEATS),
        TableOutput(store, TRAIN_POSITION_TABLE, TRAIN_POSITION_REPEATS),
        TableOutput(store, BUS_ROUTE_TABLE, BUS_ROUTE_REPEATS),
        TableOutput(store, BUS_PATTERN_TABLE, BUS_PATTERN_REPEATS),
        TableOutput(store, GTFSRT_VEHICLE_POSITION_TABLE, GTFSRT_VEHICLE_POSITION_REPEATS),
        TableOutput(
            store,
            GTFSRT_TRIP_UPDATE_TABLE,
            GTFSRT_TRIP_UPDATE_REPEATS,
            row_group_rows=WIDE_ROW_GROUP_ROWS,
            poll_step=TRIP_UPDATE_POLL_STEP,
        ),
    ]


def utc_now() -> datetime:
    return datetime.now(UTC)


def _chosen_dates(asked: Sequence[date] | None, now: datetime) -> list[date] | None:
    if not asked:
        return recent_finished_dates(now)
    try:
        for day in asked:
            check_finished(day, now)
    except UnfinishedDateError as error:
        sys.stderr.write(f"lamp-compact: {error}\n")
        return None
    return sorted(set(asked))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lamp-compact",
        description="Turn finished collection dates in the private bucket into Parquet files.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run_command = commands.add_parser(
        "run",
        help=f"Compact the {RECENT_DATES} most recent dates that have ended in Chicago, or the "
        "dates given, replacing their earlier output. When the recent dates all succeed, "
        "rewrite LAMP_COMPACT_STATE_FILE. Exit 1 when a date failed.",
    )
    run_command.add_argument(
        "--date",
        dest="dates",
        action="append",
        type=date.fromisoformat,
        metavar="YYYY-MM-DD",
        help="A collection date to compact. Give it more than once for several dates.",
    )
    return parser
