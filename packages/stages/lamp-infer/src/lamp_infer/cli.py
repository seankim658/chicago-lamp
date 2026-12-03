"""The lamp-infer command."""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from importlib.metadata import version

from lamp_batch import run_locked
from lamp_storage import Store, configure_storage_logging
from pydantic import ValidationError

from .bus_events import BusEventOutput
from .dates import RECENT_DATES, UnreadyDateError, check_ready, recent_ready_dates
from .day import DayInference, Output, Workspace
from .settings import InferSettings

logger = logging.getLogger(__name__)

EXIT_FAILED = 1
EXIT_BAD_INPUT = 2


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    return run(arguments.dates)


def run(asked: Sequence[date] | None) -> int:
    """Infer each service date, reading settings from the environment and .env.

    The run holds the batch lock, if one is set, while it infers. One date
    failing doesn't stop the others.
    """
    days = _chosen_dates(asked, utc_now())
    if days is None:
        return EXIT_BAD_INPUT
    try:
        settings = InferSettings()
    except ValidationError as error:
        sys.stderr.write(f"lamp-infer: the settings are not valid\n{error}\n")
        return EXIT_BAD_INPUT
    configure_storage_logging(settings.secrets())
    return run_locked(settings.lamp_batch_lock_file, lambda: _infer(settings, days), EXIT_BAD_INPUT)


def _infer(settings: InferSettings, days: Sequence[date]) -> int:
    workspace = Workspace(settings.lamp_infer_work_dir, settings.lamp_infer_memory_limit_mb)
    store = settings.private_store()
    inference = DayInference(store, workspace, outputs(store, version("lamp-infer")))
    results = [inference.infer(day) for day in days]
    return 0 if all(results) else EXIT_FAILED


def outputs(store: Store, pipeline_version: str) -> list[Output]:
    """Every file inference writes for a service date."""
    return [BusEventOutput(store, pipeline_version)]


def utc_now() -> datetime:
    return datetime.now(UTC)


def _chosen_dates(asked: Sequence[date] | None, now: datetime) -> list[date] | None:
    if not asked:
        return recent_ready_dates(now)
    try:
        for day in asked:
            check_ready(day, now)
    except UnreadyDateError as error:
        sys.stderr.write(f"lamp-infer: {error}\n")
        return None
    return sorted(set(asked))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lamp-infer",
        description="Turn compacted pings in the private bucket into stop events.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run_command = commands.add_parser(
        "run",
        help=f"Infer the {RECENT_DATES} most recent service dates whose next collection date "
        "has ended in Chicago, or the service dates given. Exit 1 when a date failed.",
    )
    run_command.add_argument(
        "--date",
        dest="dates",
        action="append",
        type=date.fromisoformat,
        metavar="YYYY-MM-DD",
        help="A service date to infer. Give it more than once for several dates.",
    )
    return parser
