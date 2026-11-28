"""Which buffered files are uploaded, and when each one may be.

A raw file may be uploaded as soon as it is seen, since the collector writes
each one whole and never changes it. A journal file may be uploaded once 5
minutes have passed since its hour ended, since a retry or a slow call from the
hour's last polls can still add a row just after the hour.
"""

from datetime import UTC, datetime, timedelta

from .journal import JOURNAL_PREFIX

UPLOADED_PREFIXES = ("raw/", JOURNAL_PREFIX)
JOURNAL_DELAY = timedelta(minutes=5)

_JOURNAL_NAME = "%Y%m%dT%HZ.jsonl"


class UnexpectedFileNameError(ValueError):
    """A journal file's name gives no UTC hour, so when it may be uploaded is unknown."""


def is_due(key: str, now: datetime) -> bool:
    if not key.startswith(JOURNAL_PREFIX):
        return True
    return now >= _journal_hour(key) + timedelta(hours=1) + JOURNAL_DELAY


def _journal_hour(key: str) -> datetime:
    name = key.rsplit("/", 1)[-1]
    try:
        return datetime.strptime(name, _JOURNAL_NAME).replace(tzinfo=UTC)
    except ValueError:
        raise UnexpectedFileNameError(f"journal file {key!r} is not named for a UTC hour") from None
