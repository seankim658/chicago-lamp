"""A check of the buffer for gaps in collection, lost calls, overdue uploads and the disk.

It only reads files, so it runs beside the collector and the uploader without
touching either. A feed is healthy while its newest successful poll is under 10
minutes old and it has lost no more than a tenth of its recent calls. A poll
succeeds when every one of its calls ended ok, on either attempt. A feed with
no successful poll is reported for that alone, since it has lost every call.
"""

import shutil
from collections import defaultdict
from collections.abc import Collection, Iterable
from datetime import datetime, timedelta
from pathlib import Path

from lamp_schemas import Feed
from lamp_storage import LocalStore

from .journal_attempts import Attempt, recent_attempts
from .partial_outage import LOOKBACK, lost_call_problems
from .upload_overdue import upload_problems

MAX_GAP = timedelta(minutes=10)
MIN_FREE_BYTES = 10 * 10**9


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
    newest = _newest_successes(attempts)
    problems: dict[Feed, str] = {}
    for feed in sorted(feeds):
        success = newest.get(feed.value)
        if success is None:
            problems[feed] = f"{feed}: no successful poll in the last 10 minutes"
        elif now - success > MAX_GAP:
            problems[feed] = f"{feed}: no successful poll since {success:%H:%M:%S} UTC"
    return problems


def _newest_successes(attempts: Iterable[Attempt]) -> dict[str, datetime]:
    """Map each feed to the time of its newest poll in which every call ended ok."""
    calls_ok: defaultdict[tuple[str, datetime], dict[int, bool]] = defaultdict(dict)
    for attempt in attempts:
        calls = calls_ok[(attempt.feed, attempt.poll_time_utc)]
        calls[attempt.call_index] = calls.get(attempt.call_index, False) or attempt.ok
    newest: dict[str, datetime] = {}
    for (feed, poll_time), calls in calls_ok.items():
        if all(calls.values()) and (feed not in newest or poll_time > newest[feed]):
            newest[feed] = poll_time
    return newest
