"""A feed's compacted file for a collection date, with each repeated row kept once, as first seen.

Every good response the journal names is read into rows, one response at a
time, so memory stays flat however many responses a date holds. DuckDB then
drops the rows its feed's repeat rule calls repeats and writes the rest in poll
order, so the same raw files always give the same file and a rerun replaces it
with an identical one. A ping's instant, which tells its repeats apart, is kept
in the file too.
"""

import json
from collections.abc import Iterable
from pathlib import Path
from typing import IO

from lamp_duck import identifier, parquet_rows, write_parquet
from lamp_schemas import Column, ColumnType, CompactedTable, compacted_key
from lamp_storage import Store

from .day import GatheredDay, RawResponse, Written
from .duck import read_ndjson
from .errors import InvalidRowError
from .fetch import fetch_bodies
from .repeats import Keep, RepeatRule, stamped_instant
from .rows import Row, read_rows

# Columns only compaction uses, to order rows. They never reach the file.
_RESPONSE = Column("_response", ColumnType.INTEGER)
_ROW = Column("_row", ColumnType.INTEGER)
_WORK_COLUMNS = (_RESPONSE, _ROW)


class TableOutput:
    def __init__(self, store: Store, table: CompactedTable, repeats: RepeatRule) -> None:
        if (table.instant is None) != (repeats.stamp is None):
            raise ValueError(
                f"{table.feed.value} needs a time stamp rule exactly when its table has an "
                f"instant column, got instant {table.instant} and stamp {repeats.stamp}"
            )
        self._store = store
        self._table = table
        self._repeats = repeats

    @property
    def name(self) -> str:
        return self._table.feed.value

    def write(self, gathered: GatheredDay) -> Written:
        rows = gathered.folder / f"{self.name}.jsonl"
        parquet = gathered.folder / f"{self.name}.parquet"
        with rows.open("w", encoding="utf-8") as file:
            self._write_rows(gathered.ok_responses(self._table.feed), file)
        write_parquet(gathered.connection, self._query(rows), parquet)
        key = compacted_key(self._table.feed, gathered.day)
        self._store.put(key, parquet.read_bytes())
        return Written(key, parquet_rows(gathered.connection, parquet))

    def _write_rows(self, responses: list[RawResponse], file: IO[str]) -> None:
        by_path = {response.raw_path: response for response in responses}
        bodies = fetch_bodies(self._store, by_path)
        for number, (raw_path, body) in enumerate(bodies):
            for row in self._response_rows(by_path[raw_path], body, number):
                file.write(json.dumps(row) + "\n")

    def _response_rows(self, response: RawResponse, body: bytes, number: int) -> Iterable[Row]:
        try:
            for row_number, row in enumerate(read_rows(self._table.feed, body)):
                yield {
                    "poll_time_utc": response.poll_time_utc.isoformat(),
                    "raw_path": response.raw_path,
                    **row,
                    **self._instant(row, response),
                    _RESPONSE.name: number,
                    _ROW.name: row_number,
                }
        except InvalidRowError as error:
            raise InvalidRowError(f"raw file {response.raw_path}: {error}") from None

    def _instant(self, row: Row, response: RawResponse) -> Row:
        """The row's instant column, or nothing for a table without one."""
        stamp = self._repeats.stamp
        column = self._table.instant
        if stamp is None or column is None:
            return {}
        return {column.name: stamped_instant(stamp, row, response.poll_time_utc).isoformat()}

    def _query(self, rows: Path) -> str:
        names = ", ".join(identifier(column.name) for column in self._table.columns)
        source = read_ndjson(rows, (*self._table.columns, *_WORK_COLUMNS))
        order = f"{identifier(_RESPONSE.name)}, {identifier(_ROW.name)}"
        # Every name is a constant and the path is a quoted literal, so nothing is injected.
        return (
            f"SELECT {names} FROM {source} "  # noqa: S608
            f"QUALIFY {self._first_seen(order)} ORDER BY {order}"
        )

    def _first_seen(self, order: str) -> str:
        """A condition true only for the rows the repeat rule keeps."""
        key_fields = self._repeats.fields
        if self._table.instant is not None:
            key_fields = (*key_fields, self._table.instant.name)
        key = ", ".join(identifier(name) for name in key_fields)
        if self._repeats.keep is Keep.FIRST_RESPONSE:
            response = identifier(_RESPONSE.name)
            return f"{response} = min({response}) OVER (PARTITION BY {key})"
        return f"row_number() OVER (PARTITION BY {key} ORDER BY {order}) = 1"
