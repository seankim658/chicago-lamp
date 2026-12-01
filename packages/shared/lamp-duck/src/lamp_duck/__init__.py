"""DuckDB set up the same way for every batch stage, and the SQL helpers they share."""

from .connection import connect, parquet_rows, write_parquet
from .sql import identifier, quote

__all__ = [
    "connect",
    "identifier",
    "parquet_rows",
    "quote",
    "write_parquet",
]
