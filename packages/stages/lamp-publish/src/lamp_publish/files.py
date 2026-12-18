"""The files published for each service date, copied unchanged from the private bucket.

A file is copied byte for byte, so a published file is the private one. It is
served as Parquet that may be cached for an hour, since the nightly run
rewrites the recent dates. Arrival windows stay private. A file is read
before it is copied, so one publishing can't describe is never published.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from lamp_schemas import Mode, event_key, trip_coverage_key
from lamp_storage import ObjectNotFoundError, StorageError, Store, WebHeaders

from .stats import FileStats, UnreadableFileError, file_stats

logger = logging.getLogger(__name__)

_PUBLIC_KEY = re.compile(r"(?P<mode>[a-z]+)/(?P<kind>[a-z_]+)/(?P<day>\d{4}-\d{2}-\d{2})\.parquet")
PARQUET_HEADERS = WebHeaders("application/vnd.apache.parquet", "public, max-age=3600")


class FileKind(StrEnum):
    EVENTS = "events"
    TRIP_COVERAGE = "trip_coverage"


@dataclass(frozen=True)
class PublishedFile:
    """A file published for a service date, read from one private key and written to one public."""

    kind: FileKind
    mode: Mode
    day: date

    @property
    def source(self) -> str:
        if self.kind == FileKind.EVENTS:
            return event_key(self.mode, self.day)
        return trip_coverage_key(self.mode, self.day)

    @property
    def target(self) -> str:
        return public_key(self.kind, self.mode, self.day)

    @property
    def has_coverage(self) -> bool:
        """Whether the manifest gives the file each feed's coverage, as it does an event file's."""
        return self.kind == FileKind.EVENTS


@dataclass(frozen=True)
class PublicFile:
    """A file in the public bucket, with its size in bytes, what it holds and when it was written.

    The time is when publishing wrote it, or when the bucket did for a rebuilt manifest.
    """

    file: PublishedFile
    size: int
    stats: FileStats
    written_at: datetime


@dataclass(frozen=True)
class PublishedDate:
    """The files of a service date this run published, and whether that was all of them."""

    copied: tuple[PublicFile, ...]
    complete: bool


def published_files(day: date) -> list[PublishedFile]:
    """Every file published for the service date."""
    return [
        PublishedFile(FileKind.EVENTS, Mode.BUS, day),
        PublishedFile(FileKind.EVENTS, Mode.RAIL, day),
        PublishedFile(FileKind.TRIP_COVERAGE, Mode.BUS, day),
    ]


def public_key(kind: FileKind, mode: Mode, day: date) -> str:
    """The key a file is published under, at the bucket root by mode. Only bus has trip coverage."""
    if kind == FileKind.TRIP_COVERAGE and mode != Mode.BUS:
        raise ValueError(f"only bus has trip coverage files, got {mode}")
    return f"{mode.value}/{kind.value}/{day.isoformat()}.parquet"


def parse_public_key(key: str) -> PublishedFile | None:
    """The published file a public key names, or None for any other key."""
    match = _PUBLIC_KEY.fullmatch(key)
    if match is None:
        return None
    try:
        file = PublishedFile(
            FileKind(match["kind"]), Mode(match["mode"]), date.fromisoformat(match["day"])
        )
        # Rail has no trip coverage, and a date can be written more than one way.
        named = file.target == key
    except ValueError:
        return None
    return file if named else None


class Publisher:
    """Copies a service date's files from the private bucket to the public one."""

    def __init__(self, private: Store, public: Store, clock: Callable[[], datetime]) -> None:
        self._private = private
        self._public = public
        self._clock = clock

    def publish(self, day: date) -> PublishedDate:
        """Copy every file of the date.

        A file that can't be copied leaves any earlier copy in place and doesn't
        stop the others.
        """
        files = published_files(day)
        copied = [result for file in files if (result := self._copy(file)) is not None]
        return PublishedDate(tuple(copied), len(copied) == len(files))

    def _copy(self, file: PublishedFile) -> PublicFile | None:
        try:
            data = self._private.get(file.source)
        except ObjectNotFoundError:
            logger.error("%s is not in the private bucket, so infer its date first", file.source)
            return None
        except StorageError as error:
            logger.error("could not read %s: %s", file.source, error)
            return None
        try:
            stats = file_stats(data)
        except UnreadableFileError as error:
            logger.error("did not publish %s, since %s", file.source, error)
            return None
        try:
            self._public.put(file.target, data, PARQUET_HEADERS)
        except StorageError as error:
            logger.error("could not publish %s: %s", file.target, error)
            return None
        logger.info(
            "published %s from %s, %d bytes, %d rows, pipeline version %s",
            file.target,
            file.source,
            len(data),
            stats.rows,
            stats.pipeline_version,
        )
        return PublicFile(file, len(data), stats, self._clock())
