"""How often each feed is polled, and when a poll counts as successful.

A poll succeeds when every one of its calls ended ok, on either attempt, and,
for a feed of vehicle positions, the calls listed at least one vehicle between
them, since CTA can answer ok with no vehicles while its feed is down. A single
call can list none when all its routes are out of service, so the whole poll
is judged.
"""

from collections.abc import Mapping
from datetime import timedelta
from typing import Protocol

from .feeds import Feed

POLL_INTERVALS: Mapping[Feed, timedelta] = {
    Feed.BUS_VEHICLES: timedelta(seconds=30),
    Feed.TRAIN_POSITIONS: timedelta(seconds=30),
    Feed.GTFSRT_VEHICLE_POSITIONS: timedelta(seconds=60),
    Feed.GTFSRT_TRIP_UPDATES: timedelta(minutes=15),
    Feed.GTFSRT_SERVICE_ALERTS: timedelta(minutes=5),
    Feed.BUS_ROUTES: timedelta(hours=6),
    Feed.BUS_PATTERNS: timedelta(seconds=30),
}

# Feeds whose answers list vehicles, so an answer listing none means no data.
VEHICLE_FEEDS = frozenset({Feed.BUS_VEHICLES, Feed.TRAIN_POSITIONS, Feed.GTFSRT_VEHICLE_POSITIONS})


class OkAttempt(Protocol):
    """A call's attempt that ended ok, with how many vehicles it listed, if its feed lists them."""

    @property
    def vehicles(self) -> int | None: ...


# Each call of a poll, by its index, with its attempt that ended ok, or None while none has.
PollCalls = Mapping[int, OkAttempt | None]


def poll_answered(calls: PollCalls) -> bool:
    """Whether the poll made calls and every one of them ended ok."""
    return bool(calls) and all(attempt is not None for attempt in calls.values())


def poll_succeeded(feed: str, calls: PollCalls) -> bool:
    """Whether every call ended ok and, for a feed of vehicles, they listed at least one."""
    if not poll_answered(calls):
        return False
    if feed not in VEHICLE_FEEDS:
        return True
    return sum(attempt.vehicles or 0 for attempt in calls.values() if attempt is not None) > 0
