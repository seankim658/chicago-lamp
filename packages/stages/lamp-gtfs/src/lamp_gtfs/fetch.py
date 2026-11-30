"""One fetch of CTA's GTFS zip into the archive."""

import logging
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from lamp_storage import Store

from .archive import GtfsArchive
from .download import Downloaded, Downloader, DownloadError
from .service_dates import ServiceDateMap
from .state import FetchState, StateFile
from .tables import TableWriter

logger = logging.getLogger(__name__)

CHICAGO = ZoneInfo("America/Chicago")


@dataclass(frozen=True)
class FetchReport:
    sha256: str
    downloaded: bool
    new_version: bool
    wrote_tables: bool = False

    def summary(self) -> str:
        tables = " and wrote its tables" if self.wrote_tables else ""
        if self.new_version:
            return f"stored a new GTFS version {self.sha256}{tables}"
        if self.downloaded:
            return f"downloaded GTFS version {self.sha256}, already stored{tables}"
        return f"GTFS version {self.sha256} is unchanged{tables}"


def chicago_date(now: datetime) -> date:
    return now.astimezone(CHICAGO).date()


class Fetcher:
    def __init__(self, downloader: Downloader, store: Store, state: StateFile) -> None:
        self._downloader = downloader
        self._archive = GtfsArchive(store)
        self._tables = TableWriter(store)
        self._map = ServiceDateMap(store)
        self._state = state

    def run(self, now: datetime) -> FetchReport:
        """Record today's zip as seen, storing it first if it is new, then update what uses it.

        Make sure the zip has tables, and rebuild the service date map. Raise
        DownloadError, InvalidFeedError, InvalidTableError,
        InvalidCalendarError, MissingTablesError or StorageError when the run
        fails. A run that fails before its zip is recorded leaves the saved
        state as it was, and one that fails later redoes the rest next run.
        """
        seen_on = chicago_date(now)
        known = self._known_state()
        result = self._downloader.download(None if known is None else known.validators)
        if isinstance(result, Downloaded):
            report = self._add(result, seen_on)
        else:
            report = self._still_seen(known, seen_on)
        self._map.write()
        return report

    def _add(self, result: Downloaded, seen_on: date) -> FetchReport:
        added = self._archive.add(result.data, seen_on)
        self._state.save(FetchState(added.sha256, result.validators))
        wrote_tables = self._tables.ensure(added.sha256, result.data)
        return FetchReport(added.sha256, True, added.new_version, wrote_tables)

    def _still_seen(self, known: FetchState | None, seen_on: date) -> FetchReport:
        """Record the known zip as seen today, after CTA said it is unchanged."""
        if known is None:
            raise DownloadError("CTA answered 304 Not Modified to a request with no conditions")
        self._archive.record_sighting(known.sha256, seen_on)
        self._state.save(known)
        wrote_tables = self._tables.ensure(known.sha256)
        return FetchReport(known.sha256, False, False, wrote_tables)

    def _known_state(self) -> FetchState | None:
        """The saved state, unless its zip is missing from the archive."""
        known = self._state.load()
        if known is None or self._archive.has_version(known.sha256):
            return known
        logger.warning("GTFS version %s is not in the archive, downloading again", known.sha256)
        return None
