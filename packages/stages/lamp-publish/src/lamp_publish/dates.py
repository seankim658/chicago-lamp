"""Which service dates the nightly run publishes.

The nightly run follows inference, so it publishes the dates inference has
just written: the newest service date whose next collection date has ended
in Chicago, and the two before it, which inference redoes too.
"""

from datetime import date, datetime, timedelta

from lamp_schemas import CHICAGO

RECENT_DATES = 3


def recent_dates(now: datetime) -> list[date]:
    """The recent service dates, oldest first."""
    latest = now.astimezone(CHICAGO).date() - timedelta(days=2)
    return [latest - timedelta(days=back) for back in range(RECENT_DATES - 1, -1, -1)]
