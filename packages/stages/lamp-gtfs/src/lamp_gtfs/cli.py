"""The lamp-gtfs command. Each command holds the batch lock, if one is set, while it works."""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

from lamp_batch import run_locked
from lamp_storage import S3Settings, StorageError, Store, configure_storage_logging
from pydantic import ValidationError

from .archive import Added, GtfsArchive
from .download import Downloader, DownloadError, schedule_client
from .feed import InvalidFeedError
from .fetch import Fetcher, chicago_date
from .service_dates import InvalidCalendarError, MissingTablesError, ServiceDateMap
from .settings import FetchSettings, GtfsSettings
from .state import StateFile
from .tables import InvalidTableError, TableWriter

logger = logging.getLogger(__name__)

EXIT_FAILED = 1
EXIT_BAD_INPUT = 2

# What a run that reads or writes the archive raises when it fails. Anything else is a bug.
_SCHEDULE_ERRORS = (
    InvalidFeedError,
    InvalidTableError,
    InvalidCalendarError,
    MissingTablesError,
    StorageError,
    OSError,
)


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    if arguments.command == "fetch":
        return fetch()
    if arguments.command == "tables":
        return write_missing_tables()
    return import_zip(arguments.path, arguments.date)


def fetch() -> int:
    """Fetch CTA's zip once, reading settings from the environment and .env."""
    settings = _read_settings(FetchSettings)
    if settings is None:
        return EXIT_BAD_INPUT
    configure_storage_logging(settings.secrets())
    return run_locked(settings.lamp_batch_lock_file, lambda: _fetch(settings), EXIT_BAD_INPUT)


def _fetch(settings: FetchSettings) -> int:
    state = StateFile(settings.lamp_gtfs_state_dir)
    with schedule_client() as client:
        fetcher = Fetcher(Downloader(client), settings.private_store(), state)
        try:
            report = fetcher.run(utc_now())
        except (DownloadError, *_SCHEDULE_ERRORS) as error:
            logger.error("the GTFS fetch failed: %s", error)
            return EXIT_FAILED
    logger.info("%s", report.summary())
    return 0


def import_zip(path: Path, seen_on: date) -> int:
    """Store a zip saved by hand, reading settings from the environment and .env."""
    if seen_on > chicago_date(utc_now()):
        sys.stderr.write(f"lamp-gtfs: --date {seen_on} is after today in Chicago\n")
        return EXIT_BAD_INPUT
    settings = _read_settings(GtfsSettings)
    if settings is None:
        return EXIT_BAD_INPUT
    configure_storage_logging(settings.secrets())
    return run_locked(
        settings.lamp_batch_lock_file,
        lambda: _import_zip(settings.private_store(), path, seen_on),
        EXIT_BAD_INPUT,
    )


def _import_zip(store: Store, path: Path, seen_on: date) -> int:
    try:
        data = path.read_bytes()
        added = GtfsArchive(store).add(data, seen_on)
        TableWriter(store).ensure(added.sha256, data)
        ServiceDateMap(store).write()
    except _SCHEDULE_ERRORS as error:
        logger.error("could not import %s: %s", path, error)
        return EXIT_FAILED
    logger.info("%s", _import_summary(added, seen_on))
    return 0


def write_missing_tables() -> int:
    """Write the tables of every stored version that lacks them, then the service date map.

    Settings are read as fetch reads them. One version failing doesn't stop
    the others, but leaves the map as it was, since a map can't be built
    without every version's tables.
    """
    settings = _read_settings(GtfsSettings)
    if settings is None:
        return EXIT_BAD_INPUT
    configure_storage_logging(settings.secrets())
    return run_locked(
        settings.lamp_batch_lock_file,
        lambda: _write_missing_tables(settings.private_store()),
        EXIT_BAD_INPUT,
    )


def _write_missing_tables(store: Store) -> int:
    writer = TableWriter(store)
    try:
        versions = list(GtfsArchive(store).versions())
    except StorageError as error:
        logger.error("could not list the stored GTFS versions: %s", error)
        return EXIT_FAILED
    failed = [sha256 for sha256 in versions if not _write_tables(writer, sha256)]
    logger.info("checked %d GTFS versions, %d failed", len(versions), len(failed))
    if failed:
        return EXIT_FAILED
    try:
        ServiceDateMap(store).write()
    except _SCHEDULE_ERRORS as error:
        logger.error("could not write the service date map: %s", error)
        return EXIT_FAILED
    return 0


def _write_tables(writer: TableWriter, sha256: str) -> bool:
    try:
        writer.ensure(sha256)
    except (InvalidTableError, StorageError, OSError) as error:
        logger.error("could not write the tables of GTFS version %s: %s", sha256, error)
        return False
    return True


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
        help="Download CTA's GTFS zip once, store it in LAMP_PRIVATE_BUCKET with its tables "
        "if it is new, and record it as seen today. Exit 1 when the fetch failed.",
    )
    commands.add_parser(
        "tables",
        help="Write the Parquet tables of every GTFS version in LAMP_PRIVATE_BUCKET that "
        "lacks them, then the service date map. Exit 1 when one can't be written.",
    )
    importer = commands.add_parser(
        "import",
        help="Store a GTFS zip saved by hand in LAMP_PRIVATE_BUCKET with its tables, and "
        "record it as seen on a Chicago date. Exit 1 when it can't be stored.",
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
