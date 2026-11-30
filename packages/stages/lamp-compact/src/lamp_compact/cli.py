"""The lamp-compact command."""

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime

from lamp_schemas import (
    BUS_PATTERN_TABLE,
    BUS_ROUTE_TABLE,
    BUS_VEHICLE_TABLE,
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
    TRAIN_POSITION_REPEATS,
)
from .settings import CompactSettings
from .table_output import TableOutput

EXIT_FAILED = 1
EXIT_BAD_INPUT = 2


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    return run(arguments.dates)


def run(asked: Sequence[date] | None) -> int:
    """Compact each date, reading settings from the environment and .env.

    One date failing doesn't stop the others.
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
    store = settings.private_store()
    workspace = Workspace(settings.lamp_compact_work_dir, settings.lamp_compact_memory_limit_mb)
    compactor = DayCompactor(store, workspace, outputs(store))
    results = [compactor.compact(day) for day in days]
    return 0 if all(results) else EXIT_FAILED


def outputs(store: Store) -> list[Output]:
    """Every file compaction writes for a date."""
    return [
        CoverageOutput(store),
        TableOutput(store, BUS_VEHICLE_TABLE, BUS_VEHICLE_REPEATS),
        TableOutput(store, TRAIN_POSITION_TABLE, TRAIN_POSITION_REPEATS),
        TableOutput(store, BUS_ROUTE_TABLE, BUS_ROUTE_REPEATS),
        TableOutput(store, BUS_PATTERN_TABLE, BUS_PATTERN_REPEATS),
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
        "dates given, replacing their earlier output. Exit 1 when a date failed.",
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
