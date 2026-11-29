"""The coverage journal's rows: one per call attempt, whatever happened.

Timestamps are ISO 8601 text in UTC, and a missing value is null.
"""

from dataclasses import dataclass
from enum import StrEnum


class Status(StrEnum):
    """How one call attempt went."""

    OK = "ok"
    API_ERROR = "api_error"
    HTTP_ERROR = "http_error"
    TIMEOUT = "timeout"
    CONNECTION_ERROR = "connection_error"
    PARSE_ERROR = "parse_error"


class ColumnType(StrEnum):
    TEXT = "text"
    INTEGER = "integer"
    TIMESTAMP = "timestamp"


@dataclass(frozen=True)
class Column:
    name: str
    type: ColumnType


# Every row holds these columns, in this order.
JOURNAL_COLUMNS = (
    Column("feed", ColumnType.TEXT),
    Column("poll_time_utc", ColumnType.TIMESTAMP),
    Column("call_index", ColumnType.INTEGER),
    Column("attempt", ColumnType.INTEGER),
    Column("request_url", ColumnType.TEXT),
    Column("request_time_utc", ColumnType.TIMESTAMP),
    Column("response_time_utc", ColumnType.TIMESTAMP),
    Column("status", ColumnType.TEXT),
    Column("error", ColumnType.TEXT),
    Column("http_status", ColumnType.INTEGER),
    Column("vehicle_count", ColumnType.INTEGER),
    Column("raw_path", ColumnType.TEXT),
)
