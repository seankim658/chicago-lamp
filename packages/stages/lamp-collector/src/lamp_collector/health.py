"""A check of the buffer for gaps in collection, lost calls, overdue uploads and the disk.

It only reads files, so it runs beside the collector and the uploader without
touching either. A feed is healthy while its newest successful poll is under 10
minutes old and it has lost no more than a tenth of its recent calls. A poll
succeeds when every one of its calls ended ok, on either attempt, and, for a
feed of vehicle positions, the calls listed at least one vehicle between them,
since CTA can answer ok with no vehicles while its feed is down. A single call
can list none when all its routes are out of service, so the whole poll is
judged. A feed with no successful poll is reported for that alone, since it
has lost every call.
"""

import shutil
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable
from datetime import datetime, timedelta
from pathlib import Path

from lamp_schemas import Feed
from lamp_storage import LocalStore

from .journal_attempts import Attempt, recent_attempts
from .partial_outage import LOOKBACK, lost_call_problems
from .upload_overdue import upload_problems

MAX_GAP = timedelta(minutes=10)
MIN_FREE_BYTES = 10 * 10**9
# Feeds whose answers list vehicles, so an answer listing none means no data.
VEHICLE_FEEDS = frozenset(
    {Feed.BUS_VEHICLES.value, Feed.TRAIN_POSITIONS.value, Feed.GTFSRT_VEHICLE_POSITIONS.value}
)

# Each call of a poll, with its attempt that ended ok, or None while none has.
_Calls = dict[int, Attempt | None]


class HealthCheck:
    def __init__(
        self,
        store: LocalStore,
        buffer_dir: Path,
        feeds: Collection[Feed],
        *,
        min_free_bytes: int = MIN_FREE_BYTES,
    ) -> None:
        self._store = store
        self._buffer_dir = buffer_dir
        self._feeds = sorted(feeds)
        self._min_free_bytes = min_free_bytes

    def problems(self, now: datetime) -> list[str]:
        """Describe each problem found, or return an empty list when all is well."""
        if not self._buffer_dir.is_dir():
            return [f"buffer: {self._buffer_dir} does not exist"]
        problems = self._feed_problems(now)
        problems.extend(upload_problems(self._store, now))
        disk = self._disk_problem()
        if disk is not None:
            problems.append(disk)
        return problems

    def _feed_problems(self, now: datetime) -> list[str]:
        attempts = list(recent_attempts(self._store, now, max(MAX_GAP, LOOKBACK)))
        gaps = _gap_problems(attempts, now, self._feeds)
        polling = [feed for feed in self._feeds if feed not in gaps]
        return [*gaps.values(), *lost_call_problems(attempts, now, polling)]

    def _disk_problem(self) -> str | None:
        free = shutil.disk_usage(self._buffer_dir).free
        if free >= self._min_free_bytes:
            return None
        return (
            f"disk: {free / 10**9:.1f} GB free under {self._buffer_dir}, "
            f"below {self._min_free_bytes / 10**9:.0f} GB"
        )


def _gap_problems(
    attempts: Iterable[Attempt], now: datetime, feeds: Collection[Feed]
) -> dict[Feed, str]:
    """Describe each feed whose newest successful poll is over 10 minutes old."""
    polls = _calls_by_poll(attempts)
    newest = _newest(polls, _succeeded)
    answered = _newest(polls, _answered)
    problems: dict[Feed, str] = {}
    for feed in sorted(feeds):
        success = newest.get(feed.value)
        if success is not None and now - success <= MAX_GAP:
            continue
        problems[feed] = _gap_problem(feed, success, answered.get(feed.value))
    return problems


def _gap_problem(feed: Feed, success: datetime | None, answered: datetime | None) -> str:
    """Say why the feed has no recent success, and whether its newer polls answered with none."""
    empty = answered is not None and (success is None or answered > success)
    if success is None and empty:
        return (
            f"{feed}: no poll listed any vehicles in the last 10 minutes, though some answered ok"
        )
    if success is None:
        return f"{feed}: no successful poll in the last 10 minutes"
    if empty:
        return (
            f"{feed}: no poll listed any vehicles since {success:%H:%M:%S} UTC, "
            "though later ones answered ok"
        )
    return f"{feed}: no successful poll since {success:%H:%M:%S} UTC"


def _calls_by_poll(attempts: Iterable[Attempt]) -> dict[tuple[str, datetime], _Calls]:
    """Map each feed's poll to its calls, each with its attempt that ended ok, if any."""
    polls: defaultdict[tuple[str, datetime], _Calls] = defaultdict(dict)
    for attempt in attempts:
        calls = polls[(attempt.feed, attempt.poll_time_utc)]
        if calls.get(attempt.call_index) is None:
            calls[attempt.call_index] = attempt if attempt.ok else None
    return polls


def _newest(
    polls: dict[tuple[str, datetime], _Calls], counts: Callable[[str, _Calls], bool]
) -> dict[str, datetime]:
    """Map each feed to the time of its newest poll that counts."""
    newest: dict[str, datetime] = {}
    for (feed, poll_time), calls in polls.items():
        if counts(feed, calls) and (feed not in newest or poll_time > newest[feed]):
            newest[feed] = poll_time
    return newest


def _answered(_feed: str, calls: _Calls) -> bool:
    """Whether every call of the poll ended ok."""
    return all(attempt is not None for attempt in calls.values())


def _succeeded(feed: str, calls: _Calls) -> bool:
    """Whether every call ended ok and, for a feed of vehicles, they listed at least one."""
    if not _answered(feed, calls):
        return False
    if feed not in VEHICLE_FEEDS:
        return True
    return sum(attempt.vehicles or 0 for attempt in calls.values() if attempt is not None) > 0
