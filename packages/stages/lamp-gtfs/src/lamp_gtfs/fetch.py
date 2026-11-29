"""One fetch of CTA's GTFS zip into the archive."""

import logging
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .archive import GtfsArchive
from .download import Downloaded, Downloader, DownloadError
from .state import FetchState, StateFile

logger = logging.getLogger(__name__)

CHICAGO = ZoneInfo("America/Chicago")


@dataclass(frozen=True)
class FetchReport:
    sha256: str
    downloaded: bool
    new_version: bool

    def summary(self) -> str:
        if self.new_version:
            return f"stored a new GTFS version {self.sha256}"
        if self.downloaded:
            return f"downloaded GTFS version {self.sha256}, already stored"
        return f"GTFS version {self.sha256} is unchanged"


def chicago_date(now: datetime) -> date:
    return now.astimezone(CHICAGO).date()


class Fetcher:
    def __init__(self, downloader: Downloader, archive: GtfsArchive, state: StateFile) -> None:
        self._downloader = downloader
        self._archive = archive
        self._state = state

    def run(self, now: datetime) -> FetchReport:
        """Record today's zip as seen, storing it first if it is new.

        Raise DownloadError, InvalidFeedError or StorageError when the run
        fails. A failed run leaves the saved state as it was.
        """
        seen_on = chicago_date(now)
        known = self._known_state()
        result = self._downloader.download(None if known is None else known.validators)
        if isinstance(result, Downloaded):
            return self._add(result, seen_on)
        return self._still_seen(known, seen_on)

    def _add(self, result: Downloaded, seen_on: date) -> FetchReport:
        added = self._archive.add(result.data, seen_on)
        self._state.save(FetchState(added.sha256, result.validators))
        return FetchReport(added.sha256, downloaded=True, new_version=added.new_version)

    def _still_seen(self, known: FetchState | None, seen_on: date) -> FetchReport:
        """Record the known zip as seen today, after CTA said it is unchanged."""
        if known is None:
            raise DownloadError("CTA answered 304 Not Modified to a request with no conditions")
        self._archive.record_sighting(known.sha256, seen_on)
        self._state.save(known)
        return FetchReport(known.sha256, downloaded=False, new_version=False)

    def _known_state(self) -> FetchState | None:
        """The saved state, unless its zip is missing from the archive."""
        known = self._state.load()
        if known is None or self._archive.has_version(known.sha256):
            return known
        logger.warning("GTFS version %s is not in the archive, downloading again", known.sha256)
        return None
