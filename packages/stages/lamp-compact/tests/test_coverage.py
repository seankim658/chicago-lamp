from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest
from lamp_compact.coverage import CoverageCompactor
from lamp_compact.journal import InvalidJournalError
from lamp_schemas import JOURNAL_COLUMNS
from lamp_storage import LocalStore

Row = dict[str, object]

DAY = date(2026, 11, 24)
JOURNAL_KEY = "coverage/journal/2026-11-24/20261124T06Z.jsonl"
COVERAGE_KEY = "coverage/2026-11-24.parquet"


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "bucket")


@pytest.fixture
def compactor(store: LocalStore, tmp_path: Path) -> CoverageCompactor:
    work = tmp_path / "work"
    work.mkdir()
    return CoverageCompactor(store, work)


def read_coverage(store: LocalStore, tmp_path: Path) -> duckdb.DuckDBPyRelation:
    path = tmp_path / "read.parquet"
    path.write_bytes(store.get(COVERAGE_KEY))
    return duckdb.read_parquet(str(path))


def test_the_coverage_file_holds_the_journal_columns_with_their_types(
    store: LocalStore,
    compactor: CoverageCompactor,
    tmp_path: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    store.put(JOURNAL_KEY, make_journal(make_row()))

    assert compactor.compact(DAY) == 1

    coverage = read_coverage(store, tmp_path)
    assert coverage.columns == [column.name for column in JOURNAL_COLUMNS]
    types = dict(zip(coverage.columns, (str(kind) for kind in coverage.types), strict=True))
    assert types["poll_time_utc"] == "TIMESTAMP WITH TIME ZONE"
    assert types["call_index"] == "BIGINT"
    assert types["status"] == "VARCHAR"


def test_timestamps_keep_their_instant_and_missing_values_stay_null(
    store: LocalStore,
    compactor: CoverageCompactor,
    tmp_path: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    row = make_row(response_time_utc=None, http_status=None, vehicle_count=None, raw_path=None)
    store.put(JOURNAL_KEY, make_journal(row))

    compactor.compact(DAY)

    [(poll_time, response_time, http_status)] = (
        read_coverage(store, tmp_path)
        .select("poll_time_utc, response_time_utc, http_status")
        .fetchall()
    )
    assert poll_time == datetime(2026, 11, 25, 4, 30, tzinfo=UTC)
    assert response_time is None
    assert http_status is None


def test_rows_are_sorted_by_poll_whatever_order_they_were_written_in(
    store: LocalStore,
    compactor: CoverageCompactor,
    tmp_path: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    later = "2026-11-25T04:30:30.000000+00:00"
    store.put(
        JOURNAL_KEY,
        make_journal(
            make_row(poll_time_utc=later),
            make_row(call_index=1, attempt=2),
            make_row(feed="train_positions"),
            make_row(call_index=1),
        ),
    )

    compactor.compact(DAY)

    order = read_coverage(store, tmp_path).select("feed, call_index, attempt").fetchall()
    assert order == [
        ("bus_vehicles", 1, 1),
        ("bus_vehicles", 1, 2),
        ("train_positions", 0, 1),
        ("bus_vehicles", 0, 1),
    ]


def test_compacting_a_date_again_writes_the_same_file(
    store: LocalStore,
    compactor: CoverageCompactor,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    store.put(JOURNAL_KEY, make_journal(make_row(), make_row(call_index=1)))
    compactor.compact(DAY)
    first = store.get(COVERAGE_KEY)

    compactor.compact(DAY)

    assert store.get(COVERAGE_KEY) == first


def test_a_journal_that_doesnt_parse_as_its_types_writes_nothing(
    store: LocalStore,
    compactor: CoverageCompactor,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    store.put(JOURNAL_KEY, make_journal(make_row(call_index="first")))

    with pytest.raises(duckdb.Error):
        compactor.compact(DAY)

    assert not store.exists(COVERAGE_KEY)


def test_an_invalid_journal_leaves_the_earlier_coverage_file_alone(
    store: LocalStore,
    compactor: CoverageCompactor,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    store.put(JOURNAL_KEY, make_journal(make_row()))
    compactor.compact(DAY)
    earlier = store.get(COVERAGE_KEY)
    store.put(JOURNAL_KEY, make_journal(make_row()) + b"{")

    with pytest.raises(InvalidJournalError):
        compactor.compact(DAY)

    assert store.get(COVERAGE_KEY) == earlier


def test_no_temporary_files_are_left_behind(
    store: LocalStore,
    compactor: CoverageCompactor,
    tmp_path: Path,
    make_row: Callable[..., Row],
    make_journal: Callable[..., bytes],
) -> None:
    store.put(JOURNAL_KEY, make_journal(make_row()))

    compactor.compact(DAY)

    assert list((tmp_path / "work").iterdir()) == []
