"""The coverage journal of a collection date, as one Parquet file with the journal's columns.

Rows are sorted by poll, so the same journal always gives the same file and a
rerun replaces it with an identical one.
"""

from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from lamp_schemas import JOURNAL_COLUMNS, coverage_key
from lamp_storage import Store

from .duck import connect, read_ndjson, write_parquet
from .journal import gather_journal

_SORT_ORDER = "poll_time_utc, feed, call_index, attempt"


class CoverageCompactor:
    def __init__(self, store: Store, work_dir: Path) -> None:
        self._store = store
        self._work_dir = work_dir

    def compact(self, day: date) -> int:
        """Write the date's coverage file, replacing any earlier one, and return its row count."""
        with TemporaryDirectory(dir=self._work_dir) as folder:
            journal, parquet = Path(folder) / "journal.jsonl", Path(folder) / "coverage.parquet"
            rows = gather_journal(self._store, day, journal)
            with closing(connect(Path(folder))) as connection:
                write_parquet(connection, _query(journal), parquet)
            self._store.put(coverage_key(day), parquet.read_bytes())
        return rows


def _query(journal: Path) -> str:
    names = ", ".join(column.name for column in JOURNAL_COLUMNS)
    source = read_ndjson(journal, JOURNAL_COLUMNS)
    # Column names are constants and the path is a quoted literal, so nothing is injected.
    return f"SELECT {names} FROM {source} ORDER BY {_SORT_ORDER}"  # noqa: S608
