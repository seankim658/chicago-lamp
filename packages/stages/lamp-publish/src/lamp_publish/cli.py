"""The lamp-publish command."""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime

from lamp_batch import record_success, run_locked
from lamp_schemas import Mode
from lamp_storage import PublicS3Settings, S3Settings, StorageError, configure_storage_logging
from pydantic import ValidationError

from .coverage import CoverageReader
from .dates import RECENT_DATES, recent_dates
from .files import Publisher
from .settings import PublishSettings, SameBucketError, Settings

logger = logging.getLogger(__name__)

EXIT_FAILED = 1
EXIT_BAD_INPUT = 2


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    return run(arguments.dates)


def run(asked: Sequence[date] | None) -> int:
    """Publish each service date, reading settings from the environment and .env.

    The run holds the batch lock, if one is set, while it publishes. One date
    failing doesn't stop the others. A run of the recent dates that publishes
    every file records its success in the state file. A run of chosen dates
    never does, since redoing older dates says nothing about the recent ones.
    """
    settings = _settings()
    if settings is None:
        return EXIT_BAD_INPUT
    days = sorted(set(asked)) if asked else recent_dates(utc_now())
    return run_locked(
        settings.local.lamp_batch_lock_file,
        lambda: _publish(settings, days, recent=not asked),
        EXIT_BAD_INPUT,
    )


def _settings() -> Settings | None:
    try:
        settings = Settings(S3Settings(), PublicS3Settings(), PublishSettings())
    except ValidationError as error:
        sys.stderr.write(f"lamp-publish: the settings are not valid\n{error}\n")
        return None
    except SameBucketError as error:
        sys.stderr.write(f"lamp-publish: {error}\n")
        return None
    configure_storage_logging(settings.secrets())
    return settings


def _publish(settings: Settings, days: Sequence[date], recent: bool) -> int:
    private = settings.private_store()
    publisher = Publisher(private, settings.public_store())
    coverage = CoverageReader(private)
    results = [_publish_date(publisher, coverage, day) for day in days]
    if not all(results):
        return EXIT_FAILED
    if not recent:
        return 0
    path = settings.local.lamp_publish_state_file
    try:
        record_success(path, days, utc_now())
    except OSError as error:
        logger.error("published every date, but could not record it in %s: %s", path, error)
        return EXIT_FAILED
    return 0


def _publish_date(publisher: Publisher, coverage: CoverageReader, day: date) -> bool:
    published = publisher.publish(day)
    measured = [_log_coverage(coverage, mode, day) for mode in Mode]
    return published.complete and all(measured)


def _log_coverage(coverage: CoverageReader, mode: Mode, day: date) -> bool:
    try:
        feeds = coverage.coverage(mode, day)
    except StorageError as error:
        logger.error("could not work out the %s coverage of %s: %s", mode, day, error)
        return False
    for feed in feeds:
        logger.info(
            "service date %s, %s: %s succeeded in %d of %d scheduled polls, %.2f percent",
            day,
            mode,
            feed.feed,
            feed.successful_polls,
            feed.scheduled_polls,
            feed.percent,
        )
    return True


def utc_now() -> datetime:
    return datetime.now(UTC)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lamp-publish",
        description="Copy inferred files from the private bucket to the public one.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run_command = commands.add_parser(
        "run",
        help=f"Publish the {RECENT_DATES} most recent service dates whose next collection date "
        "has ended in Chicago, or the service dates given. Exit 1 when a file failed.",
    )
    run_command.add_argument(
        "--date",
        dest="dates",
        action="append",
        type=date.fromisoformat,
        metavar="YYYY-MM-DD",
        help="A service date to publish. Give it more than once for several dates.",
    )
    return parser
