"""The lamp-publish command."""

import argparse
import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from lamp_batch import record_success, run_locked
from lamp_schemas import Mode
from lamp_storage import (
    PublicS3Settings,
    S3Settings,
    StorageError,
    Store,
    configure_storage_logging,
)
from pydantic import ValidationError

from .coverage import CoverageReader
from .dates import RECENT_DATES, recent_dates
from .files import Publisher
from .manifest import FileEntry, InvalidManifestError, Manifest, file_entry
from .manifest_store import MANIFEST_KEY, NOTICE_KEY, ManifestStore
from .rebuild import ManifestRebuilder
from .settings import PublishSettings, SameBucketError, Settings

logger = logging.getLogger(__name__)

EXIT_FAILED = 1
EXIT_BAD_INPUT = 2


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    if arguments.command == "rebuild-manifest":
        return rebuild_manifest()
    return run(arguments.dates)


def run(asked: Sequence[date] | None) -> int:
    """Publish each service date, reading settings from the environment and .env.

    The run holds the batch lock, if one is set, while it publishes. One date
    failing doesn't stop the others, and the manifest lists every file the run
    published. A run of the recent dates that publishes every file, works out
    every coverage and writes the manifest records its success in the state
    file. A run of chosen dates never does, since redoing older dates says
    nothing about the recent ones.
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


def rebuild_manifest() -> int:
    """Replace the manifest with one built from every file in the public bucket.

    It holds the batch lock, so it never runs beside a nightly run. It never
    records a success, since it publishes nothing.
    """
    settings = _settings()
    if settings is None:
        return EXIT_BAD_INPUT
    return run_locked(
        settings.local.lamp_batch_lock_file, lambda: _rebuild(settings), EXIT_BAD_INPUT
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


@dataclass(frozen=True)
class _DateResult:
    """The manifest entries of the files a date published, and whether it published every one."""

    entries: tuple[FileEntry, ...]
    complete: bool


def _publish(settings: Settings, days: Sequence[date], recent: bool) -> int:
    """Publish the dates and update the manifest, or publish nothing when it can't be read.

    A manifest that can't be read is never replaced, since rewriting it would
    drop the entries of every date this run doesn't publish.
    """
    public = settings.public_store()
    manifests = ManifestStore(public)
    try:
        manifest = manifests.load() or Manifest(utc_now(), ())
    except (InvalidManifestError, StorageError) as error:
        logger.error(
            "could not read %s, so nothing was published. Run lamp-publish rebuild-manifest "
            "to replace it: %s",
            MANIFEST_KEY,
            error,
        )
        return EXIT_FAILED
    results = _publish_dates(settings.private_store(), public, days)
    entries = tuple(entry for result in results for entry in result.entries)
    if not _save_manifest(manifests, manifest.with_files(entries, utc_now())):
        return EXIT_FAILED
    if not all(result.complete for result in results):
        return EXIT_FAILED
    return _record_success(settings.local.lamp_publish_state_file, days) if recent else 0


def _publish_dates(private: Store, public: Store, days: Sequence[date]) -> list[_DateResult]:
    publisher = Publisher(private, public, utc_now)
    coverage = CoverageReader(private)
    return [_publish_date(publisher, coverage, day) for day in days]


def _publish_date(publisher: Publisher, coverage: CoverageReader, day: date) -> _DateResult:
    published = publisher.publish(day)
    measured = {mode: coverage.measure(mode, day) for mode in Mode}
    entries = tuple(
        file_entry(copied, measured[copied.file.mode] if copied.file.has_coverage else None)
        for copied in published.copied
    )
    complete = published.complete and all(feeds is not None for feeds in measured.values())
    return _DateResult(entries, complete)


def _rebuild(settings: Settings) -> int:
    public = settings.public_store()
    rebuilder = ManifestRebuilder(public, CoverageReader(settings.private_store()))
    try:
        rebuilt = rebuilder.rebuild(utc_now())
    except StorageError as error:
        logger.error("could not list the public bucket, so the manifest is unchanged: %s", error)
        return EXIT_FAILED
    if not _save_manifest(ManifestStore(public), rebuilt.manifest):
        return EXIT_FAILED
    return 0 if rebuilt.complete else EXIT_FAILED


def _save_manifest(manifests: ManifestStore, manifest: Manifest) -> bool:
    try:
        manifests.save(manifest)
    except StorageError as error:
        logger.error("could not write %s or %s: %s", MANIFEST_KEY, NOTICE_KEY, error)
        return False
    logger.info("wrote %s, listing %d files, and %s", MANIFEST_KEY, len(manifest.files), NOTICE_KEY)
    return True


def _record_success(path: Path, days: Sequence[date]) -> int:
    try:
        record_success(path, days, utc_now())
    except OSError as error:
        logger.error("published every date, but could not record it in %s: %s", path, error)
        return EXIT_FAILED
    return 0


def utc_now() -> datetime:
    return datetime.now(UTC)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lamp-publish",
        description="Copy inferred files from the private bucket to the public one, "
        "and list them in the public bucket's manifest.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run_command = commands.add_parser(
        "run",
        help=f"Publish the {RECENT_DATES} most recent service dates whose next collection date "
        "has ended in Chicago, or the service dates given. Exit 1 when a file, a coverage "
        "or the manifest failed.",
    )
    run_command.add_argument(
        "--date",
        dest="dates",
        action="append",
        type=date.fromisoformat,
        metavar="YYYY-MM-DD",
        help="A service date to publish. Give it more than once for several dates.",
    )
    commands.add_parser(
        "rebuild-manifest",
        help=f"Replace {MANIFEST_KEY} with one built from every file in the public bucket, for "
        "when a run reports that it can't be read. It reads every published file, so it is "
        "slow. Exit 1 when a file or a coverage couldn't be described.",
    )
    return parser
