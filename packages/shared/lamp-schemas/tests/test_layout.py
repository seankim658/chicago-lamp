import re
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from lamp_schemas import (
    CallId,
    Feed,
    InvalidCallError,
    collection_date,
    compacted_key,
    coverage_key,
    journal_folder,
    journal_key,
    raw_key,
)

# 10:30 pm on 24 November in Chicago.
POLL = datetime(2026, 11, 25, 4, 30, 0, tzinfo=UTC)
CALL = CallId(POLL, call_index=3, attempt=1)


def test_key_puts_the_chicago_date_in_the_folder_and_the_utc_time_in_the_name() -> None:
    assert raw_key(Feed.BUS_VEHICLES, CALL) == (
        "raw/bus_vehicles/2026-11-24/20261125T043000Z-03-1.json.gz"
    )


def test_gtfs_realtime_keys_end_in_pb() -> None:
    key = raw_key(Feed.GTFSRT_SERVICE_ALERTS, CallId(POLL, 0, 2))

    assert key == "raw/gtfsrt_service_alerts/2026-11-24/20261125T043000Z-00-2.pb.gz"


def test_the_repeated_hour_when_daylight_saving_ends_gets_distinct_names() -> None:
    first = CallId(datetime(2026, 11, 1, 6, 30, tzinfo=UTC), 0, 1)
    second = CallId(datetime(2026, 11, 1, 7, 30, tzinfo=UTC), 0, 1)

    assert collection_date(first.poll_time_utc) == date(2026, 11, 1)
    assert collection_date(second.poll_time_utc) == date(2026, 11, 1)
    assert raw_key(Feed.TRAIN_POSITIONS, first) != raw_key(Feed.TRAIN_POSITIONS, second)


@pytest.mark.parametrize(
    ("poll_time", "call_index", "attempt", "message"),
    [
        (datetime(2026, 11, 25, 4, 30), 0, 1, "must be in UTC"),
        (datetime(2026, 11, 25, 4, 30, tzinfo=timezone(timedelta(hours=-6))), 0, 1, "in UTC"),
        (POLL.replace(microsecond=500), 0, 1, "whole second"),
        (POLL, -1, 1, "call index must be 0 to 99, got -1"),
        (POLL, 100, 1, "call index must be 0 to 99, got 100"),
        (POLL, 0, 3, "attempt must be one of (1, 2), got 3"),
    ],
)
def test_a_call_no_file_name_can_hold_is_refused(
    poll_time: datetime, call_index: int, attempt: int, message: str
) -> None:
    with pytest.raises(InvalidCallError, match=re.escape(message)):
        CallId(poll_time, call_index, attempt)


@pytest.mark.parametrize(
    ("poll_time", "key"),
    [
        (POLL, "coverage/journal/2026-11-24/20261125T04Z.jsonl"),
        (
            datetime(2026, 11, 25, 5, 59, 59, tzinfo=UTC),
            "coverage/journal/2026-11-24/20261125T05Z.jsonl",
        ),
        (
            datetime(2026, 11, 25, 6, 0, 0, tzinfo=UTC),
            "coverage/journal/2026-11-25/20261125T06Z.jsonl",
        ),
        (
            datetime(2026, 11, 1, 6, 30, tzinfo=UTC),
            "coverage/journal/2026-11-01/20261101T06Z.jsonl",
        ),
        (
            datetime(2026, 11, 1, 7, 30, tzinfo=UTC),
            "coverage/journal/2026-11-01/20261101T07Z.jsonl",
        ),
    ],
)
def test_the_file_is_the_polls_utc_hour_in_its_chicago_date(poll_time: datetime, key: str) -> None:
    assert journal_key(poll_time) == key


def test_a_dates_journal_files_share_one_folder() -> None:
    folder = journal_folder(date(2026, 11, 24))

    assert folder == "coverage/journal/2026-11-24/"
    assert journal_key(POLL).startswith(folder)


def test_a_dates_compacted_coverage_sits_beside_its_journal_folder() -> None:
    assert coverage_key(date(2026, 11, 24)) == "coverage/2026-11-24.parquet"


def test_a_compacted_file_is_named_by_its_feed_and_collection_date() -> None:
    key = compacted_key(Feed.TRAIN_POSITIONS, date(2026, 11, 24))

    assert key == "compacted/train_positions/2026-11-24.parquet"
