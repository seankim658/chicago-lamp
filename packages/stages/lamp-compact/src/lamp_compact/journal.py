"""The coverage journal of one collection date, gathered from storage into one local file.

Every row must hold exactly the journal's columns, and every file must end in a
whole row, since only finished files are uploaded. A file that breaks either
rule stops the date, so a coverage file is never built from a partial journal.
"""

import json
from datetime import date
from pathlib import Path

from lamp_schemas import JOURNAL_COLUMNS, journal_folder
from lamp_storage import Store

_COLUMN_NAMES = frozenset(column.name for column in JOURNAL_COLUMNS)


class InvalidJournalError(ValueError):
    """A collection date's journal is missing, or a file in it is not a valid journal."""


def gather_journal(store: Store, day: date, path: Path) -> int:
    """Copy every journal row of a date into one file at path, and return how many there are."""
    folder = journal_folder(day)
    keys = sorted(store.list_keys(folder))
    if not keys:
        raise InvalidJournalError(f"there are no coverage journal files under {folder}")
    rows = 0
    with path.open("wb") as gathered:
        for key in keys:
            data = store.get(key)
            rows += _count_valid_rows(key, data)
            gathered.write(data)
    return rows


def _count_valid_rows(key: str, data: bytes) -> int:
    if not data.endswith(b"\n"):
        raise InvalidJournalError(f"journal file {key} does not end in a whole row")
    lines = data.split(b"\n")[:-1]
    for number, line in enumerate(lines, start=1):
        _check_row(key, number, line)
    return len(lines)


def _check_row(key: str, number: int, line: bytes) -> None:
    try:
        row: object = json.loads(line)
    except ValueError:
        raise InvalidJournalError(f"journal file {key} row {number} is not JSON") from None
    if not isinstance(row, dict):
        raise InvalidJournalError(f"journal file {key} row {number} is not a JSON object")
    if set(row) != _COLUMN_NAMES:
        raise InvalidJournalError(
            f"journal file {key} row {number} must hold exactly the journal's columns, "
            f"got {sorted(row)}"
        )
