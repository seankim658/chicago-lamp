"""Bus pattern definitions, fetched on each collection date for every pattern a bus is seen on.

Bus vehicle polls report which patterns buses are on. A pattern with no
definition saved on the current collection date is asked for on the next
pattern poll, ten to a call. A pattern CTA answers for, with or without a
definition, isn't asked for again that date, and one whose calls keep failing
is given up after a few polls, so a bad pattern can't cost calls forever.

CTA can change a pattern without changing its ID, so when the collection date
changes every pattern is forgotten and fetched again once a bus is seen on it.
A report from a poll made before the date changed is ignored, since its
patterns belong to the earlier date.
"""

import logging
import threading
from datetime import date

from lamp_schemas import RAW_PREFIX, Feed, Status, collection_date
from lamp_storage import Store

from .feeds import MAX_IDS_PER_CALL, FeedRequest, bus_patterns
from .raw import read_saved
from .schedule import PollReport

logger = logging.getLogger(__name__)

PATTERNS_PREFIX = f"{RAW_PREFIX}{Feed.BUS_PATTERNS.value}/"
MAX_CALLS_PER_POLL = 10
MAX_FAILED_POLLS = 3


class PatternTracker:
    """Which patterns are known on the current date, and which are wanted.

    The bus and pattern threads share it.
    """

    def __init__(self, store: Store) -> None:
        self._store = store
        self._lock = threading.Lock()
        self._day: date | None = None
        self._known: set[str] = set()
        self._failed_polls: dict[str, int] = {}
        self._asked: dict[FeedRequest, tuple[str, ...]] = {}

    def load_known(self, day: date) -> int:
        """Mark each pattern saved with a definition on the date as known, and return how many."""
        defined: set[str] = set()
        for key in self._store.list_keys(f"{PATTERNS_PREFIX}{day.isoformat()}/"):
            reading = read_saved(self._store, key)
            if reading.status is Status.OK:
                defined.update(reading.pattern_ids)
        with self._lock:
            self._start_day(day)
            self._known.update(defined)
        return len(defined)

    def listen_vehicles(self, report: PollReport) -> None:
        seen = {
            pattern
            for outcome in report.outcomes
            if outcome.final.reading.status is Status.OK
            for pattern in outcome.final.reading.pattern_ids
        }
        with self._lock:
            if not self._is_current(report):
                return
            for pattern in seen - self._known:
                self._failed_polls.setdefault(pattern, 0)

    def requests(self) -> tuple[FeedRequest, ...]:
        """Calls for the wanted patterns, as many as one poll takes."""
        with self._lock:
            wanted = sorted(self._failed_polls)[: MAX_CALLS_PER_POLL * MAX_IDS_PER_CALL]
            batches = [
                tuple(wanted[start : start + MAX_IDS_PER_CALL])
                for start in range(0, len(wanted), MAX_IDS_PER_CALL)
            ]
            self._asked = {bus_patterns(batch): batch for batch in batches}
            return tuple(self._asked)

    def listen_patterns(self, report: PollReport) -> None:
        with self._lock:
            current = self._is_current(report)
            for outcome in report.outcomes:
                final = outcome.final
                asked = self._asked.pop(final.result.request, ())
                if not current:
                    continue
                if final.reading.status is Status.OK:
                    self._answered(asked, final.reading.pattern_ids)
                else:
                    self._failed(asked)

    def _is_current(self, report: PollReport) -> bool:
        """Move on to the report's date when it is newer, and say whether the report counts."""
        day = collection_date(report.poll_time_utc)
        if self._day is not None and day < self._day:
            return False
        if day != self._day:
            if self._day is not None:
                logger.info(
                    "collection date %s began, so bus patterns are fetched again as buses use them",
                    day,
                )
            self._start_day(day)
        return True

    def _start_day(self, day: date) -> None:
        self._day = day
        self._known.clear()
        self._failed_polls.clear()

    def _answered(self, asked: tuple[str, ...], defined: tuple[str, ...]) -> None:
        for pattern in asked:
            self._failed_polls.pop(pattern, None)
            self._known.add(pattern)
            if pattern not in defined:
                logger.warning("CTA has no definition for bus pattern %s", pattern)
        self._known.update(defined)

    def _failed(self, asked: tuple[str, ...]) -> None:
        for pattern in asked:
            if pattern not in self._failed_polls:
                continue
            self._failed_polls[pattern] += 1
            if self._failed_polls[pattern] >= MAX_FAILED_POLLS:
                del self._failed_polls[pattern]
                self._known.add(pattern)
                logger.warning(
                    "gave up on bus pattern %s after %d failed polls", pattern, MAX_FAILED_POLLS
                )
