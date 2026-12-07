"""A check for feeds that lose many of their calls while whole polls still get through.

The gap check passes as long as one poll succeeds in full every 10 minutes, so
a feed can lose a share of its calls for far longer unnoticed. This check reads
the 15 minutes before the newest minute, whose retries may still be under way,
and reports a feed when over 10 percent of its calls there failed on every
attempt. A feed with no calls there is left to the gap check.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable
from datetime import datetime, timedelta

from lamp_schemas import Feed

from .journal_attempts import Attempt

WINDOW = timedelta(minutes=15)
SETTLE = timedelta(minutes=1)
LOOKBACK = WINDOW + SETTLE
MAX_LOST_PERCENT = 10


def lost_call_problems(
    attempts: Iterable[Attempt], now: datetime, feeds: Collection[Feed]
) -> list[str]:
    """Describe each feed that lost over 10 percent of its calls in the window."""
    end = now - SETTLE
    calls = _call_outcomes(attempts, end - WINDOW, end)
    problems: list[str] = []
    for feed in sorted(feeds):
        outcomes = calls.get(feed.value, {})
        lost = sum(1 for ok in outcomes.values() if not ok)
        if lost * 100 > len(outcomes) * MAX_LOST_PERCENT:
            problems.append(
                f"{feed}: {lost} of {len(outcomes)} calls ({lost / len(outcomes):.1%}) "
                f"failed on every attempt in the 15 minutes to {end:%H:%M:%S} UTC"
            )
    return problems


def _call_outcomes(
    attempts: Iterable[Attempt], start: datetime, end: datetime
) -> dict[str, dict[tuple[datetime, int], bool]]:
    """Map each feed's calls polled from start until end to whether any attempt ended ok."""
    outcomes: defaultdict[str, dict[tuple[datetime, int], bool]] = defaultdict(dict)
    for attempt in attempts:
        if not start <= attempt.poll_time_utc < end:
            continue
        calls = outcomes[attempt.feed]
        call = (attempt.poll_time_utc, attempt.call_index)
        calls[call] = calls.get(call, False) or attempt.ok
    return outcomes
