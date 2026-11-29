"""Where raw responses, journal files and compacted files are stored, and how they are named.

A folder is the Chicago date of a poll, and a file name is its UTC time, so a
file can be placed in time without any other record.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .feeds import Feed

CHICAGO = ZoneInfo("America/Chicago")

RAW_PREFIX = "raw/"
JOURNAL_PREFIX = "coverage/journal/"
COVERAGE_PREFIX = "coverage/"
COMPACTED_PREFIX = "compacted/"

# Times in file names, always UTC.
RAW_TIME_FORMAT = "%Y%m%dT%H%M%SZ"
JOURNAL_NAME_FORMAT = "%Y%m%dT%HZ.jsonl"

# The call index is written with two digits.
MAX_CALLS_PER_POLL = 100
ATTEMPTS = (1, 2)


class InvalidCallError(ValueError):
    """A call was described in a way no raw file name can hold."""


@dataclass(frozen=True)
class CallId:
    """Where one call attempt sits in the poll schedule.

    The poll time is the scheduled time in UTC, to the whole second, so every
    call of one poll shares it.
    """

    poll_time_utc: datetime
    call_index: int
    attempt: int

    def __post_init__(self) -> None:
        _check_poll_time(self.poll_time_utc)
        if not 0 <= self.call_index < MAX_CALLS_PER_POLL:
            raise InvalidCallError(
                f"call index must be 0 to {MAX_CALLS_PER_POLL - 1}, got {self.call_index}"
            )
        if self.attempt not in ATTEMPTS:
            raise InvalidCallError(f"attempt must be one of {ATTEMPTS}, got {self.attempt}")


def collection_date(poll_time_utc: datetime) -> date:
    """The Chicago date on which a poll was made."""
    return poll_time_utc.astimezone(CHICAGO).date()


def raw_key(feed: Feed, call: CallId) -> str:
    """The storage key of a call's raw response.

    The extension is the format the feed was asked for, even when CTA answered
    in another one.
    """
    folder = f"{RAW_PREFIX}{feed.value}/{collection_date(call.poll_time_utc).isoformat()}"
    stamp = call.poll_time_utc.strftime(RAW_TIME_FORMAT)
    return f"{folder}/{stamp}-{call.call_index:02d}-{call.attempt}.{feed.extension}.gz"


def journal_key(poll_time_utc: datetime) -> str:
    """The journal file for a poll, named by the poll's hour, not the time of the call.

    A retry sent just after the hour still joins its poll's file.
    """
    folder = f"{JOURNAL_PREFIX}{collection_date(poll_time_utc).isoformat()}"
    return f"{folder}/{poll_time_utc.strftime(JOURNAL_NAME_FORMAT)}"


def journal_folder(day: date) -> str:
    """The folder holding every journal file of one collection date."""
    return f"{JOURNAL_PREFIX}{day.isoformat()}/"


def coverage_key(day: date) -> str:
    """The compacted coverage journal of one collection date."""
    return f"{COVERAGE_PREFIX}{day.isoformat()}.parquet"


def compacted_key(feed: Feed, day: date) -> str:
    """The compacted file of one feed and collection date."""
    return f"{COMPACTED_PREFIX}{feed.value}/{day.isoformat()}.parquet"


def _check_poll_time(poll_time: datetime) -> None:
    if poll_time.utcoffset() != timedelta(0):
        raise InvalidCallError(f"poll time must be in UTC, got {poll_time.isoformat()}")
    if poll_time.microsecond:
        raise InvalidCallError(
            f"poll time must be a whole second, since file names drop fractions, "
            f"got {poll_time.isoformat()}"
        )
