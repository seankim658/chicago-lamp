"""Which collection dates may be compacted: only those that have ended in Chicago.

A poll belongs to its Chicago date, so a date still under way would be compacted
before its last polls were made.
"""

from datetime import date, datetime, timedelta

from lamp_schemas import CHICAGO

# The nightly run redoes this many dates, so it picks up files uploaded late.
RECENT_DATES = 3


class UnfinishedDateError(ValueError):
    """A date was asked for before it ended in Chicago."""


def recent_finished_dates(now: datetime, count: int = RECENT_DATES) -> list[date]:
    """The count most recent dates that have ended in Chicago, oldest first."""
    today = _chicago_today(now)
    return [today - timedelta(days=back) for back in range(count, 0, -1)]


def check_finished(day: date, now: datetime) -> None:
    if day >= _chicago_today(now):
        raise UnfinishedDateError(f"{day} has not ended in Chicago yet, so it can't be compacted")


def _chicago_today(now: datetime) -> date:
    return now.astimezone(CHICAGO).date()
