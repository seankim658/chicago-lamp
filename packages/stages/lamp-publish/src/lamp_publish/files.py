"""The files published for each service date, copied unchanged from the private bucket.

A file is copied byte for byte, so a published file is the private one. It is
served as Parquet that may be cached for an hour, since the nightly run
rewrites the recent dates. Arrival windows stay private. A file is read
before it is copied, so one publishing can't describe is never published.
"""

import logging
from dataclasses import dataclass
from datetime import date

from lamp_schemas import Mode, event_key, trip_coverage_key
from lamp_storage import ObjectNotFoundError, StorageError, Store, WebHeaders

from .stats import FileStats, UnreadableFileError, file_stats

logger = logging.getLogger(__name__)

PARQUET_HEADERS = WebHeaders("application/vnd.apache.parquet", "public, max-age=3600")


@dataclass(frozen=True)
class PublishedFile:
    """A private file and the public key it is published under."""

    source: str
    target: str


@dataclass(frozen=True)
class CopiedFile:
    """A file this run published, with its size in bytes and what it holds."""

    file: PublishedFile
    size: int
    stats: FileStats


@dataclass(frozen=True)
class PublishedDate:
    """The files of a service date this run published, and whether that was all of them."""

    copied: tuple[CopiedFile, ...]
    complete: bool


def published_files(day: date) -> list[PublishedFile]:
    """Every file published for the service date."""
    return [
        PublishedFile(event_key(Mode.BUS, day), public_event_key(Mode.BUS, day)),
        PublishedFile(event_key(Mode.RAIL, day), public_event_key(Mode.RAIL, day)),
        PublishedFile(trip_coverage_key(Mode.BUS, day), public_trip_coverage_key(Mode.BUS, day)),
    ]


def public_event_key(mode: Mode, day: date) -> str:
    return f"{mode.value}/events/{day.isoformat()}.parquet"


def public_trip_coverage_key(mode: Mode, day: date) -> str:
    return f"{mode.value}/trip_coverage/{day.isoformat()}.parquet"


class Publisher:
    """Copies a service date's files from the private bucket to the public one."""

    def __init__(self, private: Store, public: Store) -> None:
        self._private = private
        self._public = public

    def publish(self, day: date) -> PublishedDate:
        """Copy every file of the date.

        A file that can't be copied leaves any earlier copy in place and doesn't
        stop the others.
        """
        files = published_files(day)
        copied = [result for file in files if (result := self._copy(file)) is not None]
        return PublishedDate(tuple(copied), len(copied) == len(files))

    def _copy(self, file: PublishedFile) -> CopiedFile | None:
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
        return CopiedFile(file, len(data), stats)
