"""A check for buffered files that have waited too long for a verified upload.

Until a file is uploaded, the buffer holds its only copy. A file is overdue once
more than 2 hours have passed since it became due without its upload being
logged. With no upload log at all, every due file counts as not uploaded.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from lamp_storage import LocalStore

from .upload_log import InvalidUploadLogError, UploadLog
from .upload_rules import UPLOADED_PREFIXES, UnexpectedFileNameError, due_time

MAX_UPLOAD_WAIT = timedelta(hours=2)


@dataclass(frozen=True)
class _Overdue:
    """The overdue files found, counted, with the one due earliest."""

    count: int
    oldest_key: str
    oldest_due: datetime


def upload_problems(buffer: LocalStore, now: datetime) -> list[str]:
    """Describe overdue uploads, and any file or log line the check can't read."""
    try:
        uploaded = UploadLog(buffer).entries().keys()
    except InvalidUploadLogError as error:
        return [f"upload: {error}"]
    problems: list[str] = []
    overdue: _Overdue | None = None
    for key in _buffered_keys(buffer):
        if key in uploaded:
            continue
        try:
            due = due_time(key)
        except UnexpectedFileNameError as error:
            problems.append(f"upload: {error}")
            continue
        if now - due > MAX_UPLOAD_WAIT:
            overdue = _count(overdue, key, due)
    if overdue is not None:
        problems.insert(0, _describe(overdue))
    return problems


def _buffered_keys(buffer: LocalStore) -> list[str]:
    return [key for prefix in UPLOADED_PREFIXES for key in buffer.list_keys(prefix)]


def _count(overdue: _Overdue | None, key: str, due: datetime) -> _Overdue:
    if overdue is None:
        return _Overdue(1, key, due)
    if due < overdue.oldest_due:
        return _Overdue(overdue.count + 1, key, due)
    return _Overdue(overdue.count + 1, overdue.oldest_key, overdue.oldest_due)


def _describe(overdue: _Overdue) -> str:
    files = "file has" if overdue.count == 1 else "files have"
    return (
        f"upload: {overdue.count} {files} waited over 2 hours, the oldest "
        f"{overdue.oldest_key}, due since {overdue.oldest_due:%Y-%m-%d %H:%M} UTC"
    )
