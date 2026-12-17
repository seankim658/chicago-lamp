"""The files published for each service date, copied unchanged from the private bucket.

A file is copied byte for byte, so a published file is the private one. It is
served as Parquet that may be cached for an hour, since the nightly run
rewrites the recent dates. Arrival windows stay private.
"""

import logging
from dataclasses import dataclass
from datetime import date

from lamp_schemas import Mode, event_key, trip_coverage_key
from lamp_storage import ObjectNotFoundError, StorageError, Store, WebHeaders

logger = logging.getLogger(__name__)

PARQUET_HEADERS = WebHeaders("application/vnd.apache.parquet", "public, max-age=3600")


@dataclass(frozen=True)
class PublishedFile:
    """A private file and the public key it is published under."""

    source: str
    target: str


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

    def publish(self, day: date) -> bool:
        """Copy every file of the date, and return whether all of them were copied.

        A file that can't be copied leaves any earlier copy in place and doesn't
        stop the others.
        """
        copied = [self._copy(file) for file in published_files(day)]
        return all(copied)

    def _copy(self, file: PublishedFile) -> bool:
        try:
            data = self._private.get(file.source)
        except ObjectNotFoundError:
            logger.error("%s is not in the private bucket, so infer its date first", file.source)
            return False
        except StorageError as error:
            logger.error("could not read %s: %s", file.source, error)
            return False
        try:
            self._public.put(file.target, data, PARQUET_HEADERS)
        except StorageError as error:
            logger.error("could not publish %s: %s", file.target, error)
            return False
        logger.info("published %s from %s, %d bytes", file.target, file.source, len(data))
        return True
