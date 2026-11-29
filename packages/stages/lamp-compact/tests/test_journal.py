import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from lamp_compact.journal import InvalidJournalError, gather_journal
from lamp_storage import LocalStore

Row = dict[str, object]

DAY = date(2026, 11, 24)
FIRST_HOUR = "coverage/journal/2026-11-24/20261124T06Z.jsonl"
SECOND_HOUR = "coverage/journal/2026-11-24/20261124T07Z.jsonl"


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "bucket")


def test_every_row_of_the_date_is_gathered_in_hour_order(
    store: LocalStore,
    tmp_path: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    store.put(SECOND_HOUR, make_journal(make_row(call_index=2)))
    store.put(FIRST_HOUR, make_journal(make_row(call_index=0), make_row(call_index=1)))
    store.put("coverage/journal/2026-11-25/20261125T06Z.jsonl", make_journal(make_row()))
    gathered = tmp_path / "journal.jsonl"

    assert gather_journal(store, DAY, gathered) == 3

    rows = [json.loads(line) for line in gathered.read_bytes().splitlines()]
    assert [row["call_index"] for row in rows] == [0, 1, 2]


def test_a_date_with_no_journal_is_refused(store: LocalStore, tmp_path: Path) -> None:
    with pytest.raises(InvalidJournalError, match="no coverage journal files under"):
        gather_journal(store, DAY, tmp_path / "journal.jsonl")


def test_a_file_ending_in_half_a_row_is_refused(
    store: LocalStore,
    tmp_path: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    store.put(FIRST_HOUR, make_journal(make_row()) + b'{"feed": "bus')

    with pytest.raises(InvalidJournalError, match=f"{FIRST_HOUR} does not end in a whole row"):
        gather_journal(store, DAY, tmp_path / "journal.jsonl")


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (b"not json", "row 2 is not JSON"),
        (b"[1, 2]", "row 2 is not a JSON object"),
        (b'{"feed": "bus_vehicles"}', "row 2 must hold exactly the journal's columns"),
    ],
)
def test_a_row_that_is_not_a_journal_row_is_refused(
    store: LocalStore,
    tmp_path: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
    line: bytes,
    message: str,
) -> None:
    store.put(FIRST_HOUR, make_journal(make_row()) + line + b"\n")

    with pytest.raises(InvalidJournalError, match=message):
        gather_journal(store, DAY, tmp_path / "journal.jsonl")


def test_a_row_with_a_column_too_many_is_refused(
    store: LocalStore,
    tmp_path: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    store.put(FIRST_HOUR, make_journal(make_row(surprise=1)))

    with pytest.raises(InvalidJournalError, match="'surprise'"):
        gather_journal(store, DAY, tmp_path / "journal.jsonl")
