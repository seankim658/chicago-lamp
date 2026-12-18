"""How much of a service date's polling succeeded, for each feed an event file was built from.

A date's polls are those scheduled within its mode's service hours: from 3
a.m. to 3 a.m. the next day for bus, as Bus Tracker's service day runs, and
from midnight to midnight for rail, in Chicago time. Polls are scheduled on
the wall clock, every interval counted from the Unix epoch. A scheduled poll
succeeds by the same rule the health check uses, and one with no rows in the
coverage log counts as failed.
"""

import logging
import tempfile
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from lamp_duck import connect, quote
from lamp_schemas import (
    CHICAGO,
    POLL_INTERVALS,
    Feed,
    Mode,
    PollCalls,
    Status,
    collection_date,
    coverage_key,
    poll_succeeded,
)
from lamp_storage import StorageError, Store

logger = logging.getLogger(__name__)

# The feeds each mode's event files are built from.
MODE_FEEDS: dict[Mode, tuple[Feed, ...]] = {
    Mode.BUS: (Feed.BUS_VEHICLES, Feed.GTFSRT_VEHICLE_POSITIONS),
    Mode.RAIL: (Feed.TRAIN_POSITIONS, Feed.GTFSRT_VEHICLE_POSITIONS),
}
# The hour in Chicago at which each mode's service date starts.
SERVICE_START_HOUR = {Mode.BUS: 3, Mode.RAIL: 0}
# The log of one collection date is small, so this leaves the collector room.
MEMORY_LIMIT_MB = 100

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class FeedCoverage:
    feed: Feed
    scheduled_polls: int
    successful_polls: int

    @property
    def percent(self) -> float:
        """The share of scheduled polls that succeeded, from 0 to 100."""
        if self.scheduled_polls == 0:
            return 0.0
        return 100 * self.successful_polls / self.scheduled_polls


@dataclass(frozen=True)
class _OkAttempt:
    vehicles: int | None


@dataclass(frozen=True)
class _Row:
    feed: str
    poll_seconds: int
    call_index: int
    ok: bool
    vehicles: int | None


def service_hours(mode: Mode, day: date) -> tuple[datetime, datetime]:
    """The start and end, in UTC, of the hours a mode's service date covers."""
    start_time = time(SERVICE_START_HOUR[mode], tzinfo=CHICAGO)
    start = datetime.combine(day, start_time)
    end = datetime.combine(day + timedelta(days=1), start_time)
    return start.astimezone(UTC), end.astimezone(UTC)


def scheduled_polls(start: datetime, end: datetime, interval: timedelta) -> list[datetime]:
    """Every poll time from start up to but not including end."""
    first = -((_EPOCH - start) // interval)
    last = -((_EPOCH - end) // interval)
    return [_EPOCH + index * interval for index in range(first, last)]


class CoverageReader:
    """Works out a service date's coverage from the coverage logs in the private bucket."""

    def __init__(self, store: Store) -> None:
        self._store = store

    def coverage(self, mode: Mode, day: date) -> list[FeedCoverage]:
        """The coverage of each feed the mode's event files are built from.

        Raises ObjectNotFoundError when a collection date in the service hours
        has no coverage log, since its polls can't be judged.
        """
        start, end = service_hours(mode, day)
        feeds = MODE_FEEDS[mode]
        polls = _polls(self._read_rows(_collection_dates(start, end), feeds, start, end))
        return [_feed_coverage(feed, start, end, polls) for feed in feeds]

    def measure(self, mode: Mode, day: date) -> list[FeedCoverage] | None:
        """Log each feed's coverage of the date and return it, or None if it can't be worked out."""
        try:
            feeds = self.coverage(mode, day)
        except StorageError as error:
            logger.error("could not work out the %s coverage of %s: %s", mode, day, error)
            return None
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
        return feeds

    def _read_rows(
        self, days: Sequence[date], feeds: Sequence[Feed], start: datetime, end: datetime
    ) -> list[_Row]:
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for day in days:
                path = Path(folder) / f"{day.isoformat()}.parquet"
                path.write_bytes(self._store.get(coverage_key(day)))
                paths.append(path)
            connection = connect(Path(folder), MEMORY_LIMIT_MB)
            try:
                rows = connection.execute(
                    _rows_query(paths, feeds), [_seconds(start), _seconds(end)]
                ).fetchall()
            finally:
                connection.close()
        return [_Row(*row) for row in rows]


def _rows_query(paths: Sequence[Path], feeds: Sequence[Feed]) -> str:
    files = ", ".join(quote(str(path)) for path in paths)
    names = ", ".join(quote(feed.value) for feed in feeds)
    # The paths and feed names are quoted literals, so nothing is injected.
    return f"""
        SELECT feed, epoch(poll_time_utc)::BIGINT, call_index, status = {quote(Status.OK)},
            vehicle_count
        FROM read_parquet([{files}])
        WHERE feed IN ({names})
            AND epoch(poll_time_utc) >= ? AND epoch(poll_time_utc) < ?
    """  # noqa: S608


def _collection_dates(start: datetime, end: datetime) -> list[date]:
    """The collection dates whose polls can fall in the hours."""
    first = collection_date(start)
    last = collection_date(end - timedelta(seconds=1))
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


def _polls(rows: Iterable[_Row]) -> dict[tuple[str, int], PollCalls]:
    """Map each poll to its calls, each with its attempt that ended ok, if any."""
    polls: defaultdict[tuple[str, int], dict[int, _OkAttempt | None]] = defaultdict(dict)
    for row in rows:
        calls = polls[(row.feed, row.poll_seconds)]
        if calls.get(row.call_index) is None:
            calls[row.call_index] = _OkAttempt(row.vehicles) if row.ok else None
    return dict(polls)


def _feed_coverage(
    feed: Feed, start: datetime, end: datetime, polls: dict[tuple[str, int], PollCalls]
) -> FeedCoverage:
    scheduled = scheduled_polls(start, end, POLL_INTERVALS[feed])
    successful = sum(
        1
        for poll_time in scheduled
        if poll_succeeded(feed, polls.get((feed, _seconds(poll_time)), {}))
    )
    return FeedCoverage(feed, len(scheduled), successful)


def _seconds(moment: datetime) -> int:
    return int((moment - _EPOCH).total_seconds())
