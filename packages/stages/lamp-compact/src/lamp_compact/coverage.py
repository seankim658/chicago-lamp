"""The coverage journal of a collection date, as one Parquet file with the journal's columns.

Rows are sorted by poll, so the same journal always gives the same file and a
rerun replaces it with an identical one.
"""

from lamp_duck import write_parquet
from lamp_schemas import JOURNAL_COLUMNS, coverage_key
from lamp_storage import Store

from .day import GatheredDay, Written
from .duck import read_ndjson

_SORT_ORDER = "poll_time_utc, feed, call_index, attempt"
_PARQUET_FILE = "coverage.parquet"


class CoverageOutput:
    def __init__(self, store: Store) -> None:
        self._store = store

    @property
    def name(self) -> str:
        return "coverage"

    def write(self, gathered: GatheredDay) -> Written:
        parquet = gathered.folder / _PARQUET_FILE
        write_parquet(gathered.connection, _query(gathered), parquet)
        key = coverage_key(gathered.day)
        self._store.put(key, parquet.read_bytes())
        return Written(key, gathered.journal_rows)


def _query(gathered: GatheredDay) -> str:
    names = ", ".join(column.name for column in JOURNAL_COLUMNS)
    source = read_ndjson(gathered.journal, JOURNAL_COLUMNS)
    # Column names are constants and the path is a quoted literal, so nothing is injected.
    return f"SELECT {names} FROM {source} ORDER BY {_SORT_ORDER}"  # noqa: S608
