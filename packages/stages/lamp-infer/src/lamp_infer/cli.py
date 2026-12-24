"""The lamp-infer command."""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from lamp_batch import record_success, run_locked
from lamp_duck import connect
from lamp_storage import StorageError, Store, configure_storage_logging
from pydantic import ValidationError

from .bus_day import BusGathering, GatheredBusDay
from .bus_events import BusEventOutput
from .bus_trip_coverage import BusTripCoverageOutput
from .dates import RECENT_DATES, UnreadyDateError, check_ready, recent_ready_dates
from .day import DayInference, ModeRun, ModeWork, Output, Workspace
from .inputs import MissingInputError
from .observations import InvalidObservationsError, read_observations
from .rail_day import GatheredRailDay, RailGathering
from .rail_events import RailEventOutput
from .rail_trip_coverage import RailTripCoverageOutput
from .rail_windows import RailArrivalWindowOutput
from .settings import InferSettings
from .station_check import ArrivalWindow, RailEvent, WindowKey, check_observations
from .station_check_files import StationCheckFiles, service_dates_to_read
from .station_report import station_report

logger = logging.getLogger(__name__)

EXIT_FAILED = 1
EXIT_BAD_INPUT = 2


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    if arguments.command == "compare":
        return compare(arguments.observations)
    return run(arguments.dates)


def run(asked: Sequence[date] | None) -> int:
    """Infer each service date, reading settings from the environment and .env.

    The run holds the batch lock, if one is set, while it infers. One date
    failing doesn't stop the others. A run of the recent dates that writes
    every output records its success in the state file. A run of chosen dates
    never does, since redoing older dates says nothing about the recent ones.
    """
    days = _chosen_dates(asked, utc_now())
    if days is None:
        return EXIT_BAD_INPUT
    settings = _settings()
    if settings is None:
        return EXIT_BAD_INPUT
    return run_locked(
        settings.lamp_batch_lock_file,
        lambda: _infer(settings, days, recent=not asked),
        EXIT_BAD_INPUT,
    )


def compare(path: Path) -> int:
    """Compare a file of observers' timings with the rail files of their dates, and print a report.

    It only reads, so it doesn't wait for the batch lock.
    """
    try:
        read = read_observations(path)
    except (OSError, InvalidObservationsError) as error:
        sys.stderr.write(f"lamp-infer: could not read {path}: {error}\n")
        return EXIT_BAD_INPUT
    settings = _settings()
    if settings is None:
        return EXIT_BAD_INPUT
    days = service_dates_to_read(read.observations)
    try:
        events, windows = _station_check_inputs(settings, days)
    except (MissingInputError, StorageError) as error:
        sys.stderr.write(f"lamp-infer: could not read the rail files: {error}\n")
        return EXIT_FAILED
    checked = check_observations(read.observations, events, windows)
    sys.stdout.write(station_report(read, days, checked))
    return 0


def _settings() -> InferSettings | None:
    try:
        settings = InferSettings()
    except ValidationError as error:
        sys.stderr.write(f"lamp-infer: the settings are not valid\n{error}\n")
        return None
    configure_storage_logging(settings.secrets())
    return settings


def _station_check_inputs(
    settings: InferSettings, days: Sequence[date]
) -> tuple[list[RailEvent], dict[WindowKey, ArrivalWindow]]:
    if not days:
        return [], {}
    with TemporaryDirectory(dir=settings.lamp_infer_work_dir) as folder:
        connection = connect(Path(folder), settings.lamp_infer_memory_limit_mb)
        try:
            files = StationCheckFiles(settings.private_store(), connection, Path(folder))
            return files.events(days), files.windows(days)
        finally:
            connection.close()


def _infer(settings: InferSettings, days: Sequence[date], recent: bool) -> int:
    workspace = Workspace(settings.lamp_infer_work_dir, settings.lamp_infer_memory_limit_mb)
    store = settings.private_store()
    inference = DayInference(workspace, modes(store, version("lamp-infer")))
    results = [inference.infer(day) for day in days]
    if not all(results):
        return EXIT_FAILED
    if not recent:
        return 0
    return _record_success(settings, days)


def _record_success(settings: InferSettings, days: Sequence[date]) -> int:
    path = settings.lamp_infer_state_file
    try:
        record_success(path, days, utc_now())
    except OSError as error:
        logger.error("inferred every date, but could not record it in %s: %s", path, error)
        return EXIT_FAILED
    return 0


def modes(store: Store, pipeline_version: str) -> list[ModeRun]:
    """Every mode inference runs for a service date, with the files each one writes."""
    bus_outputs: list[Output[GatheredBusDay]] = [
        BusEventOutput(store, pipeline_version),
        BusTripCoverageOutput(store, pipeline_version),
    ]
    rail_outputs: list[Output[GatheredRailDay]] = [
        RailEventOutput(store, pipeline_version),
        RailArrivalWindowOutput(store, pipeline_version),
        RailTripCoverageOutput(store, pipeline_version),
    ]
    return [
        ModeWork(BusGathering(store), bus_outputs),
        ModeWork(RailGathering(store), rail_outputs),
    ]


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
    compare_command = commands.add_parser(
        "compare",
        help="Compare a CSV of observers' platform timings with the rail events and arrival "
        "windows of their dates, and print how many fell within their windows. "
        "Exit 1 when a rail file can't be read, and 2 when the CSV is not valid.",
    )
    compare_command.add_argument(
        "--observations",
        type=Path,
        required=True,
        metavar="CSV",
        help="The file of observations, in the website's observation format.",
    )
    return parser
