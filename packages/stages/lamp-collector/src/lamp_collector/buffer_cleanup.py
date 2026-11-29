"""Removal of buffered copies that object storage already holds.

A copy is removed once its upload is logged, its bytes still match the logged
size and MD5, and the time in its file name is more than 7 days old. Bus route
lists and pattern definitions are always kept, since the collector reads them
when it starts. A copy that fails a check is kept, so a mistake here costs disk
space and never the only copy of a file.
"""

import logging
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from lamp_storage import LocalStore

from .patterns import PATTERNS_PREFIX
from .routes import ROUTES_PREFIX
from .upload_log import UploadEntry, UploadLog, upload_entry
from .upload_rules import UPLOADED_PREFIXES, UnexpectedFileNameError, name_time

logger = logging.getLogger(__name__)

KEEP_FOR = timedelta(days=7)
ALWAYS_KEPT = (ROUTES_PREFIX, PATTERNS_PREFIX)


@dataclass(frozen=True)
class CleanupReport:
    deleted: int = 0
    problems: int = 0

    @property
    def ok(self) -> bool:
        return self.problems == 0


class _Outcome(Enum):
    KEPT = "kept"
    DELETED = "deleted"
    PROBLEM = "problem"


class BufferCleaner:
    def __init__(self, buffer: LocalStore, log: UploadLog, *, delete: bool = True) -> None:
        self._buffer = buffer
        self._log = log
        self._delete = delete

    def run(self, now: datetime) -> CleanupReport:
        """Delete every copy that qualifies, or with deletion off only count them.

        The count in the report is of copies deleted, or that would have been.
        """
        uploaded = self._log.entries()
        deleted: Counter[str] = Counter()
        problems = 0
        for key in self._candidate_keys():
            outcome = self._clean(key, uploaded.get(key), now)
            if outcome is _Outcome.DELETED:
                deleted[_folder(key)] += 1
            elif outcome is _Outcome.PROBLEM:
                problems += 1
        self._summarise(deleted)
        return CleanupReport(deleted.total(), problems)

    def _candidate_keys(self) -> Iterator[str]:
        for prefix in UPLOADED_PREFIXES:
            for key in self._buffer.list_keys(prefix):
                if not key.startswith(ALWAYS_KEPT):
                    yield key

    def _clean(self, key: str, logged: UploadEntry | None, now: datetime) -> _Outcome:
        if logged is None:
            return _Outcome.KEPT
        try:
            named_for = name_time(key)
        except UnexpectedFileNameError as error:
            logger.error("%s, so its buffered copy is kept", error)
            return _Outcome.PROBLEM
        if now - named_for <= KEEP_FOR:
            return _Outcome.KEPT
        if upload_entry(key, self._buffer.get(key)) != logged:
            logger.error("%s no longer matches its logged upload, so it is kept", key)
            return _Outcome.PROBLEM
        if self._delete:
            self._buffer.delete(key)
        return _Outcome.DELETED

    def _summarise(self, deleted: Counter[str]) -> None:
        verb = "deleted" if self._delete else "would delete"
        for folder, count in sorted(deleted.items()):
            copies = "copy" if count == 1 else "copies"
            logger.info("%s %d buffered %s in %s", verb, count, copies, folder)


def _folder(key: str) -> str:
    return key.rsplit("/", 1)[0] + "/"
