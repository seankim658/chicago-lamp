import json
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

from lamp_compact.duck import DEFAULT_MEMORY_LIMIT_MB, read_ndjson
from lamp_duck import connect
from lamp_schemas import Column, ColumnType


def test_every_column_type_reads_from_ndjson(tmp_path: Path) -> None:
    columns = [Column(f"a_{kind.value}", kind) for kind in ColumnType]
    row = {
        "a_text": "20261127 23:59:51",
        "a_integer": 4521,
        "a_double": 41.848053000001,
        "a_boolean": True,
        "a_date": "2026-11-27",
        "a_timestamp": "2026-11-25T04:30:00+00:00",
        "a_json": {"newField": "1"},
        "a_text_list": ["wk", "sat"],
    }
    source = tmp_path / "rows.jsonl"
    source.write_text(json.dumps(row) + "\n")

    # The query is built from constant column names and a quoted path.
    query = f"SELECT * FROM {read_ndjson(source, columns)}"  # noqa: S608
    with closing(connect(tmp_path, DEFAULT_MEMORY_LIMIT_MB)) as connection:
        result = connection.execute(query).fetchone()

    assert result == (
        "20261127 23:59:51",
        4521,
        41.848053000001,
        True,
        date(2026, 11, 27),
        datetime(2026, 11, 25, 4, 30, tzinfo=UTC),
        '{"newField":"1"}',
        ["wk", "sat"],
    )
