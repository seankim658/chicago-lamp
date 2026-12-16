"""Reading back the call attempts the collector has journaled in its buffer.

Rows are read as written, so a row still being appended is left out rather
than read in half.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

from lamp_schemas import Status, journal_key
from lamp_storage import LocalStore

_HOUR = timedelta(hours=1)


class InvalidJournalRowError(ValueError):
    """A journal row lacks a field the check reads, or holds the wrong type."""


@dataclass(frozen=True)
class Attempt:
    """One call attempt, with how many vehicles its response listed for a feed that lists them."""

    feed: str
    poll_time_utc: datetime
    call_index: int
    ok: bool
    vehicles: int | None = None


def recent_attempts(store: LocalStore, now: datetime, lookback: timedelta) -> Iterator[Attempt]:
    """Read every journal file that can hold a poll made in the lookback before now."""
    for key in _journal_keys(now - lookback, now):
        if not store.exists(key):
            continue
        # The collector may be partway through appending the last line.
        for line in store.get(key).split(b"\n")[:-1]:
            yield _attempt(json.loads(line))


def _journal_keys(start: datetime, end: datetime) -> list[str]:
    keys: list[str] = []
    hour = _hour(start)
    while hour <= end:
        keys.append(journal_key(hour))
        hour += _HOUR
    return keys


def _attempt(row: object) -> Attempt:
    if not isinstance(row, dict):
        raise InvalidJournalRowError(f"a journal row must be an object, got {row!r}")
    feed, poll_time = row.get("feed"), row.get("poll_time_utc")
    call_index, status = row.get("call_index"), row.get("status")
    if not isinstance(feed, str) or not isinstance(poll_time, str):
        raise InvalidJournalRowError(f"a journal row needs a feed and poll time, got {row!r}")
    if not isinstance(call_index, int) or not isinstance(status, str):
        raise InvalidJournalRowError(f"a journal row needs a call index and status, got {row!r}")
    vehicles = row.get("vehicle_count")
    if vehicles is not None and (not isinstance(vehicles, int) or isinstance(vehicles, bool)):
        raise InvalidJournalRowError(f"a journal row's vehicle_count must be a number, got {row!r}")
    poll = datetime.fromisoformat(poll_time)
    return Attempt(feed, poll, call_index, status == Status.OK, vehicles)


def _hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)
