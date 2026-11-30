from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from lamp_compact.day import DayCompactor, GatheredDay, RawResponse, Workspace, Written
from lamp_schemas import Feed
from lamp_storage import LocalStore, StorageError

Row = dict[str, object]

DAY = date(2026, 11, 24)
JOURNAL_KEY = "coverage/journal/2026-11-24/20261124T06Z.jsonl"
FIRST_POLL = "2026-11-25T04:30:00.000000+00:00"
SECOND_POLL = "2026-11-25T04:30:30.000000+00:00"


class RecordingOutput:
    """An output that keeps what it was given, or fails with the error it holds."""

    def __init__(self, name: str, error: Exception | None = None) -> None:
        self._name = name
        self._error = error
        self.seen: list[GatheredDay] = []
        self.responses: list[RawResponse] = []

    @property
    def name(self) -> str:
        return self._name

    def write(self, gathered: GatheredDay) -> Written:
        self.seen.append(gathered)
        self.responses = gathered.ok_responses(Feed.BUS_VEHICLES)
        if self._error is not None:
            raise self._error
        return Written(f"compacted/{self._name}.parquet", len(self.responses))


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "bucket")


@pytest.fixture
def work_dir(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    work.mkdir()
    return work


def test_every_output_gets_the_same_gathered_journal(
    store: LocalStore,
    work_dir: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    store.put(JOURNAL_KEY, make_journal(make_row(), make_row(call_index=1)))
    first, second = RecordingOutput("first"), RecordingOutput("second")

    assert DayCompactor(store, Workspace(work_dir), [first, second]).compact(DAY)

    [gathered] = first.seen
    assert second.seen == [gathered]
    assert gathered.day == DAY
    assert gathered.journal_rows == 2


def test_ok_responses_are_the_feeds_saved_good_calls_in_poll_order(
    store: LocalStore,
    work_dir: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    def raw(poll: str, call: int, attempt: int) -> str:
        stamp = poll[:19].replace("-", "").replace(":", "")
        return f"raw/bus_vehicles/2026-11-24/{stamp}Z-{call:02d}-{attempt}.json.gz"

    store.put(
        JOURNAL_KEY,
        make_journal(
            make_row(poll_time_utc=SECOND_POLL, raw_path=raw(SECOND_POLL, 0, 1)),
            make_row(call_index=1, attempt=2, raw_path=raw(FIRST_POLL, 1, 2)),
            make_row(call_index=1, status="api_error", raw_path=raw(FIRST_POLL, 1, 1)),
            make_row(call_index=2, status="timeout", raw_path=None),
            make_row(feed="train_positions"),
            make_row(raw_path=raw(FIRST_POLL, 0, 1)),
        ),
    )
    output = RecordingOutput("bus")

    DayCompactor(store, Workspace(work_dir), [output]).compact(DAY)

    first = datetime(2026, 11, 25, 4, 30, tzinfo=UTC)
    second = datetime(2026, 11, 25, 4, 30, 30, tzinfo=UTC)
    assert output.responses == [
        RawResponse(raw(FIRST_POLL, 0, 1), first),
        RawResponse(raw(FIRST_POLL, 1, 2), first),
        RawResponse(raw(SECOND_POLL, 0, 1), second),
    ]


def test_a_failing_output_does_not_stop_the_next_one(
    store: LocalStore,
    work_dir: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
    caplog: pytest.LogCaptureFixture,
) -> None:
    store.put(JOURNAL_KEY, make_journal(make_row()))
    failing = RecordingOutput("bus", StorageError("raw file missing"))
    after = RecordingOutput("train")

    assert not DayCompactor(store, Workspace(work_dir), [failing, after]).compact(DAY)

    assert len(after.seen) == 1
    assert "could not write bus for 2026-11-24: raw file missing" in caplog.text


def test_a_date_whose_journal_cant_be_gathered_writes_no_output(
    store: LocalStore, work_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    output = RecordingOutput("bus")

    assert not DayCompactor(store, Workspace(work_dir), [output]).compact(DAY)

    assert output.seen == []
    assert "could not compact 2026-11-24" in caplog.text
    assert list(work_dir.iterdir()) == []
