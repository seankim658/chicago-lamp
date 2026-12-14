from datetime import UTC, datetime

import pytest
from lamp_compact.errors import InvalidRowError
from lamp_compact.repeats import (
    BUS_VEHICLE_STAMP,
    TRAIN_POSITION_STAMP,
    PosixStamp,
    stamped_instant,
)


def test_a_time_is_read_in_chicago() -> None:
    poll = datetime(2026, 11, 28, 5, 59, 55, tzinfo=UTC)

    instant = stamped_instant(BUS_VEHICLE_STAMP, {"tmstmp": "20261127 23:59:51"}, poll)

    assert instant == datetime(2026, 11, 28, 5, 59, 51, tzinfo=UTC)


@pytest.mark.parametrize(
    ("poll", "expected"),
    [
        (
            datetime(2027, 11, 7, 6, 30, 30, tzinfo=UTC),
            datetime(2027, 11, 7, 6, 30, 15, tzinfo=UTC),
        ),
        (
            datetime(2027, 11, 7, 7, 30, 30, tzinfo=UTC),
            datetime(2027, 11, 7, 7, 30, 15, tzinfo=UTC),
        ),
    ],
    ids=["first 1:30", "second 1:30"],
)
def test_a_time_in_the_repeated_hour_is_the_instant_nearest_its_poll(
    poll: datetime, expected: datetime
) -> None:
    ping = {"prdt": "2027-11-07T01:30:15"}

    assert stamped_instant(TRAIN_POSITION_STAMP, ping, poll) == expected


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (None, "tmstmp is needed to tell repeated pings apart, got None"),
        ("2026-11-27 23:59:51", "tmstmp must look like %Y%m%d %H:%M:%S, got '2026-11-27 23:59:51'"),
    ],
)
def test_a_missing_or_unreadable_time_stops_the_response(value: object, message: str) -> None:
    poll = datetime(2026, 11, 28, 6, tzinfo=UTC)

    with pytest.raises(InvalidRowError) as raised:
        stamped_instant(BUS_VEHICLE_STAMP, {"tmstmp": value}, poll)

    assert str(raised.value) == message


def test_a_posix_time_is_its_one_instant_however_far_from_its_poll() -> None:
    poll = datetime(2027, 11, 7, 9, tzinfo=UTC)

    instant = stamped_instant(PosixStamp("timestamp"), {"timestamp": 1_800_000_000}, poll)

    assert instant == datetime(2027, 1, 15, 8, 0, tzinfo=UTC)


@pytest.mark.parametrize("value", [None, "1825831815", True], ids=["missing", "text", "boolean"])
def test_a_posix_time_that_is_not_a_whole_number_stops_the_response(value: object) -> None:
    poll = datetime(2026, 11, 28, 6, tzinfo=UTC)

    with pytest.raises(InvalidRowError, match="timestamp is needed to tell repeated pings apart"):
        stamped_instant(PosixStamp("timestamp"), {"timestamp": value}, poll)


def test_a_row_without_an_optional_posix_time_has_no_instant() -> None:
    poll = datetime(2026, 11, 28, 6, tzinfo=UTC)

    stamp = PosixStamp("timestamp", optional=True)

    assert stamped_instant(stamp, {"timestamp": None}, poll) is None
