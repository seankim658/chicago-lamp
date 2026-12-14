"""One collection date's compaction, which gathers the date's journal once and writes each output.

A journal that can't be gathered stops the whole date, since every output is
built from it. After that each output stands alone, so one that fails leaves
the others written and its own earlier file in place.
"""

import logging
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

import duckdb
from lamp_duck import connect
from lamp_schemas import JOURNAL_COLUMNS, Feed, Status
from lamp_storage import StorageError, Store

from .duck import DEFAULT_MEMORY_LIMIT_MB, read_ndjson
from .errors import InvalidRowError
from .fetch import InvalidRawFileError
from .journal import InvalidJournalError, gather_journal

logger = logging.getLogger(__name__)

_JOURNAL_FILE = "journal.jsonl"


@dataclass(frozen=True)
class Workspace:
    """Where a date's temporary files go, and how much memory DuckDB uses before spilling there."""

    folder: Path
    memory_limit_mb: int = DEFAULT_MEMORY_LIMIT_MB


@dataclass(frozen=True)
class RawResponse:
    """A raw file the journal names as a good response, with the poll it answered."""

    raw_path: str
    poll_time_utc: datetime


@dataclass(frozen=True)
class GatheredDay:
    """A date's journal in one local file, with a work folder and a DuckDB connection beside it."""

    day: date
    folder: Path
    journal: Path
    journal_rows: int
    connection: duckdb.DuckDBPyConnection

    def ok_responses(self, feed: Feed) -> list[RawResponse]:
        """The feed's responses that were judged ok and saved, in poll order."""
        source = read_ndjson(self.journal, JOURNAL_COLUMNS)
        # The source is built from constants and a quoted path, and values are parameters.
        query = (
            f"SELECT raw_path, poll_time_utc FROM {source} "  # noqa: S608
            "WHERE feed = ? AND status = ? AND raw_path IS NOT NULL "
            "ORDER BY poll_time_utc, call_index, attempt"
        )
        rows = self.connection.execute(query, [feed.value, Status.OK.value]).fetchall()
        return [RawResponse(raw_path, poll_time) for raw_path, poll_time in rows]


@dataclass(frozen=True)
class Written:
    key: str
    rows: int


class Output(Protocol):
    """One file compaction writes for each date, replacing any earlier one."""

    @property
    def name(self) -> str: ...

    def write(self, gathered: GatheredDay) -> Written: ...


# What a failing date or output raises. Anything else is a bug and stops the run.
COMPACTION_ERRORS = (
    InvalidJournalError,
    InvalidRawFileError,
    InvalidRowError,
    StorageError,
    duckdb.Error,
    OSError,
)


class DayCompactor:
    def __init__(self, store: Store, workspace: Workspace, outputs: Sequence[Output]) -> None:
        self._store = store
        self._workspace = workspace
        self._outputs = tuple(outputs)

    def compact(self, day: date) -> bool:
        """Write every output of the date, and return whether all of them were written."""
        with TemporaryDirectory(dir=self._workspace.folder) as folder:
            journal = Path(folder) / _JOURNAL_FILE
            try:
                rows = gather_journal(self._store, day, journal)
            except COMPACTION_ERRORS as error:
                logger.error("could not compact %s: %s", day, error)
                return False
            memory_limit_mb = self._workspace.memory_limit_mb
            with closing(connect(Path(folder), memory_limit_mb)) as connection:
                gathered = GatheredDay(day, Path(folder), journal, rows, connection)
                results = [_write(output, gathered) for output in self._outputs]
        return all(results)


def _write(output: Output, gathered: GatheredDay) -> bool:
    try:
        written = output.write(gathered)
    except COMPACTION_ERRORS as error:
        logger.error("could not write %s for %s: %s", output.name, gathered.day, error)
        return False
    logger.info("compacted %s: %d rows into %s", gathered.day, written.rows, written.key)
    return True
