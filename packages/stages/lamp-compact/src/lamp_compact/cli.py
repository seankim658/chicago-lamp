"""The lamp-compact command."""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime

import duckdb
from lamp_schemas import coverage_key
from lamp_storage import StorageError, configure_storage_logging
from pydantic import ValidationError

from .coverage import CoverageCompactor
from .dates import RECENT_DATES, UnfinishedDateError, check_finished, recent_finished_dates
from .journal import InvalidJournalError
from .settings import CompactSettings

logger = logging.getLogger(__name__)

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
    compactor = CoverageCompactor(settings.private_store(), settings.lamp_compact_work_dir)
    results = [_compact(compactor, day) for day in days]
    return 0 if all(results) else EXIT_FAILED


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


def _compact(compactor: CoverageCompactor, day: date) -> bool:
    try:
        rows = compactor.compact(day)
    except (InvalidJournalError, StorageError, duckdb.Error, OSError) as error:
        logger.error("could not compact %s: %s", day, error)
        return False
    logger.info("compacted %s: %d journal rows into %s", day, rows, coverage_key(day))
    return True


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
