"""The published data dictionary names every published column and time method, and nothing more."""

import re
from pathlib import Path

from lamp_schemas import EVENT_COLUMNS, TRIP_COVERAGE_COLUMNS, Column, ColumnType, TimeMethod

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

# A section starts at a second-level heading. Documented rows start with a
# name in backticks, so header, divider and group rows don't match.
_SECTION = re.compile(r"^##\s+(.+?)\s*$")
_NAMED_ROW = re.compile(r"^\|\s*`(\w+)`\s*\|([^|]*)\|")


def _table(section: str) -> dict[str, str]:
    """Each name in the tables under the section's heading, with its second cell."""
    rows: dict[str, str] = {}
    current: str | None = None
    for line in DICTIONARY.read_text(encoding="utf-8").splitlines():
        heading = _SECTION.match(line)
        if heading is not None:
            current = heading.group(1)
        row = _NAMED_ROW.match(line)
        if row is not None and current == section:
            rows[row.group(1)] = row.group(2).strip()
    return rows


def _types(columns: tuple[Column, ...]) -> dict[str, str]:
    return {column.name: TYPE_WORDS[column.type] for column in columns}


def test_dictionary_documents_every_event_column_and_no_other() -> None:
    documented = set(_table("Columns"))

    assert documented == {column.name for column in EVENT_COLUMNS}


def test_dictionary_gives_each_event_column_its_type() -> None:
    documented = _table("Columns")
    expected = _types(EVENT_COLUMNS)

    assert {name: documented.get(name) for name in expected} == expected


def test_dictionary_documents_every_trip_coverage_column_and_no_other() -> None:
    documented = set(_table("Bus trip coverage"))

    assert documented == {column.name for column in TRIP_COVERAGE_COLUMNS}


def test_dictionary_gives_each_trip_coverage_column_its_type() -> None:
    documented = _table("Bus trip coverage")
    expected = _types(TRIP_COVERAGE_COLUMNS)

    assert {name: documented.get(name) for name in expected} == expected


def test_dictionary_documents_every_time_method_and_no_other() -> None:
    documented = set(_table("Time methods"))

    assert documented == {method.value for method in TimeMethod}
