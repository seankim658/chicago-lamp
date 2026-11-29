"""Which buffered files are uploaded, and when each one is due.

A raw file is due from its poll time, since the collector writes each one whole
and never changes it. A journal file is due once 5 minutes have passed since
its hour ended, since a retry or a slow call from the hour's last polls can
still add a row just after the hour.
"""

from datetime import UTC, datetime, timedelta

from lamp_schemas import JOURNAL_NAME_FORMAT, JOURNAL_PREFIX, RAW_PREFIX, RAW_TIME_FORMAT

UPLOADED_PREFIXES = (RAW_PREFIX, JOURNAL_PREFIX)
JOURNAL_DELAY = timedelta(minutes=5)


class UnexpectedFileNameError(ValueError):
    """A file's name gives no time, so when it is due is unknown."""


def is_due(key: str, now: datetime) -> bool:
    """A raw file is always due, so its name is never read."""
    if not key.startswith(JOURNAL_PREFIX):
        return True
    return now >= due_time(key)


def due_time(key: str) -> datetime:
    if key.startswith(JOURNAL_PREFIX):
        return name_time(key) + timedelta(hours=1) + JOURNAL_DELAY
    return name_time(key)


def name_time(key: str) -> datetime:
    """The poll time a raw file is named for, or the start of a journal file's hour."""
    name = key.rsplit("/", 1)[-1]
    if key.startswith(JOURNAL_PREFIX):
        return _parse_time(key, name, JOURNAL_NAME_FORMAT, "a UTC hour")
    return _parse_time(key, name.split("-", 1)[0], RAW_TIME_FORMAT, "a UTC poll time")


def _parse_time(key: str, text: str, pattern: str, meaning: str) -> datetime:
    try:
        return datetime.strptime(text, pattern).replace(tzinfo=UTC)
    except ValueError:
        raise UnexpectedFileNameError(f"file {key!r} is not named for {meaning}") from None
