"""Which service dates may be inferred: only those whose next collection date has ended in Chicago.

A trip can run past midnight into the next collection date, so a service date
is complete only once that date has ended too.
"""

from datetime import date, datetime, timedelta

from lamp_schemas import CHICAGO

# The nightly run redoes this many service dates, the ones whose collection
# dates the nightly compaction may have just rewritten.
RECENT_DATES = 3


class UnreadyDateError(ValueError):
    """A service date was asked for before its next collection date ended in Chicago."""


def recent_ready_dates(now: datetime, count: int = RECENT_DATES) -> list[date]:
    """The count most recent ready service dates, oldest first."""
    latest = _chicago_today(now) - timedelta(days=2)
    return [latest - timedelta(days=back) for back in range(count - 1, -1, -1)]


def check_ready(day: date, now: datetime) -> None:
    following = day + timedelta(days=1)
    if following >= _chicago_today(now):
        raise UnreadyDateError(
            f"service date {day} needs collection date {following}, "
            "which has not ended in Chicago yet"
        )


def _chicago_today(now: datetime) -> date:
    return now.astimezone(CHICAGO).date()
