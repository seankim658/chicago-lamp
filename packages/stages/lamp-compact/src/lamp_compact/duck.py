"""How much memory compaction gives DuckDB, and how it reads JSON rows into typed columns."""

from collections.abc import Iterable
from pathlib import Path

from lamp_duck import quote
from lamp_schemas import Column

# Under this limit a date of bus pings, the largest file, takes about 0.5 GB in
# all, which leaves room for the collector on a small host.
DEFAULT_MEMORY_LIMIT_MB = 400


def read_ndjson(path: Path, columns: Iterable[Column]) -> str:
    """A query reading newline-delimited JSON at path into the given columns and types."""
    types = ", ".join(
        f"{quote(column.name)}: {quote(column.type.duckdb_type)}" for column in columns
    )
    return f"read_json({quote(str(path))}, format = 'newline_delimited', columns = {{{types}}})"
