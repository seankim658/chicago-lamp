"""The lamp-gtfs command."""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

from lamp_storage import S3Settings, StorageError, configure_storage_logging
from pydantic import ValidationError

from .archive import Added, GtfsArchive
from .download import Downloader, DownloadError, schedule_client
from .feed import InvalidFeedError
from .fetch import Fetcher, chicago_date
from .settings import FetchSettings
from .state import StateFile

logger = logging.getLogger(__name__)

EXIT_FAILED = 1
EXIT_BAD_INPUT = 2


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    if arguments.command == "fetch":
        return fetch()
    return import_zip(arguments.path, arguments.date)


def fetch() -> int:
    """Fetch CTA's zip once, reading settings from the environment and .env."""
    settings = _read_settings(FetchSettings)
    if settings is None:
        return EXIT_BAD_INPUT
    configure_storage_logging(settings.secrets())
    archive = GtfsArchive(settings.private_store())
    with schedule_client() as client:
        fetcher = Fetcher(Downloader(client), archive, StateFile(settings.lamp_gtfs_state_dir))
        try:
            report = fetcher.run(utc_now())
        except (DownloadError, InvalidFeedError, StorageError) as error:
            logger.error("the GTFS fetch failed: %s", error)
            return EXIT_FAILED
    logger.info("%s", report.summary())
    return 0


def import_zip(path: Path, seen_on: date) -> int:
    """Store a zip saved by hand, reading settings from the environment and .env."""
    if seen_on > chicago_date(utc_now()):
        sys.stderr.write(f"lamp-gtfs: --date {seen_on} is after today in Chicago\n")
        return EXIT_BAD_INPUT
    settings = _read_settings(S3Settings)
    if settings is None:
        return EXIT_BAD_INPUT
    configure_storage_logging(settings.secrets())
    try:
        added = GtfsArchive(settings.private_store()).add(path.read_bytes(), seen_on)
    except (OSError, InvalidFeedError, StorageError) as error:
        logger.error("could not import %s: %s", path, error)
        return EXIT_FAILED
    logger.info("%s", _import_summary(added, seen_on))
    return 0


def utc_now() -> datetime:
    return datetime.now(UTC)


def _read_settings[Kind: S3Settings](kind: type[Kind]) -> Kind | None:
    try:
        return kind()
    except ValidationError as error:
        sys.stderr.write(f"lamp-gtfs: the settings are not valid\n{error}\n")
        return None


def _import_summary(added: Added, seen_on: date) -> str:
    stored = "stored a new" if added.new_version else "already had"
    return f"{stored} GTFS version {added.sha256}, recorded as seen on {seen_on}"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lamp-gtfs", description="Archive CTA's GTFS schedule.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "fetch",
        help="Download CTA's GTFS zip once, store it in LAMP_PRIVATE_BUCKET if it is new, "
        "and record it as seen today. Exit 1 when the fetch failed.",
    )
    importer = commands.add_parser(
        "import",
        help="Store a GTFS zip saved by hand in LAMP_PRIVATE_BUCKET, and record it as seen "
        "on a Chicago date. Exit 1 when it can't be stored.",
    )
    importer.add_argument("path", type=Path, help="the saved zip")
    importer.add_argument(
        "--date", required=True, type=_iso_date, help="the Chicago date it was downloaded"
    )
    return parser


def _iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date like 2026-11-27") from None
