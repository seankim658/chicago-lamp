"""A feed's compacted file for a collection date, with each ping once, as its first poll saw it.

Every good response the journal names is read into rows, one response at a
time, so memory stays flat however many responses a date holds. DuckDB then
keeps the first row of each ping and writes them in poll order, so the same
raw files always give the same file and a rerun replaces it with an identical
one.
"""

import json
from collections.abc import Iterable
from pathlib import Path
from typing import IO

from lamp_schemas import Column, ColumnType, PingTable, compacted_key
from lamp_storage import Store

from .day import GatheredDay, RawResponse, Written
from .duck import identifier, parquet_rows, read_ndjson, write_parquet
from .fetch import fetch_bodies
from .instants import PingIdentity, ping_instant
from .pings import InvalidPingError, Row, read_pings

# Columns only compaction uses, to order rows and find repeats. They never reach the file.
_RESPONSE = Column("_response", ColumnType.INTEGER)
_PING = Column("_ping", ColumnType.INTEGER)
_INSTANT = Column("_instant", ColumnType.TIMESTAMP)
_WORK_COLUMNS = (_RESPONSE, _PING, _INSTANT)


class PingOutput:
    def __init__(self, store: Store, table: PingTable, identity: PingIdentity) -> None:
        self._store = store
        self._table = table
        self._identity = identity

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
            pings = read_pings(self._table.feed, body)
            for ping_number, ping in enumerate(pings):
                instant = ping_instant(self._identity, ping, response.poll_time_utc)
                yield {
                    "poll_time_utc": response.poll_time_utc.isoformat(),
                    "raw_path": response.raw_path,
                    **ping,
                    _RESPONSE.name: number,
                    _PING.name: ping_number,
                    _INSTANT.name: instant.isoformat(),
                }
        except InvalidPingError as error:
            raise InvalidPingError(f"raw file {response.raw_path}: {error}") from None

    def _query(self, rows: Path) -> str:
        names = ", ".join(identifier(column.name) for column in self._table.columns)
        source = read_ndjson(rows, (*self._table.columns, *_WORK_COLUMNS))
        ping = ", ".join(identifier(name) for name in (*self._identity.fields, _INSTANT.name))
        order = f"{identifier(_RESPONSE.name)}, {identifier(_PING.name)}"
        # Every name is a constant and the path is a quoted literal, so nothing is injected.
        return (
            f"SELECT {names} FROM {source} "  # noqa: S608
            f"QUALIFY row_number() OVER (PARTITION BY {ping} ORDER BY {order}) = 1 "
            f"ORDER BY {order}"
        )
