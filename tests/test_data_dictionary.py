"""The published data dictionary names every event column and time method, and nothing more."""

import re
from pathlib import Path

from lamp_schemas import EVENT_COLUMNS, ColumnType, TimeMethod

DICTIONARY = Path(__file__).parents[1] / "site" / "src" / "content" / "data-dictionary.md"

# The words the dictionary's Type column uses for each column type.
TYPE_WORDS = {
    ColumnType.TEXT: "string",
    ColumnType.INTEGER: "int",
    ColumnType.DOUBLE: "double",
    ColumnType.BOOLEAN: "bool",
    ColumnType.DATE: "date",
    ColumnType.TIMESTAMP: "timestamp",
}

# A table's header row starts with a plain word. Group rows start in bold and
# documented rows with a name in backticks, so neither matches.
_HEADER = re.compile(r"^\|\s*(\w+)\s*\|")
_NAMED_ROW = re.compile(r"^\|\s*`(\w+)`\s*\|([^|]*)\|")


def _table(heading: str) -> dict[str, str]:
    """Each name in the table whose first header is the heading, with its second cell."""
    rows: dict[str, str] = {}
    current: str | None = None
    for line in DICTIONARY.read_text(encoding="utf-8").splitlines():
        header = _HEADER.match(line)
        if header is not None:
            current = header.group(1)
        row = _NAMED_ROW.match(line)
        if row is not None and current == heading:
            rows[row.group(1)] = row.group(2).strip()
    return rows


def test_dictionary_documents_every_event_column_and_no_other() -> None:
    documented = set(_table("Column"))

    assert documented == {column.name for column in EVENT_COLUMNS}


def test_dictionary_gives_each_event_column_its_type() -> None:
    documented = _table("Column")
    expected = {column.name: TYPE_WORDS[column.type] for column in EVENT_COLUMNS}

    assert {name: documented.get(name) for name in expected} == expected


def test_dictionary_documents_every_time_method_and_no_other() -> None:
    documented = set(_table("Method"))

    assert documented == {method.value for method in TimeMethod}
