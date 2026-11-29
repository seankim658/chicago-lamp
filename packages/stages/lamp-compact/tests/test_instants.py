from datetime import UTC, datetime

import pytest
from lamp_compact.instants import BUS_IDENTITY, TRAIN_IDENTITY, ping_instant
from lamp_compact.pings import InvalidPingError


def test_a_time_is_read_in_chicago() -> None:
    poll = datetime(2026, 11, 28, 5, 59, 55, tzinfo=UTC)

    instant = ping_instant(BUS_IDENTITY, {"tmstmp": "20261127 23:59:51"}, poll)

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

    assert ping_instant(TRAIN_IDENTITY, ping, poll) == expected


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (None, "tmstmp is needed to tell repeated pings apart, got None"),
        ("2026-11-27 23:59:51", "tmstmp must look like %Y%m%d %H:%M:%S, got '2026-11-27 23:59:51'"),
    ],
)
def test_a_missing_or_unreadable_time_stops_the_response(value: object, message: str) -> None:
    poll = datetime(2026, 11, 28, 6, tzinfo=UTC)

    with pytest.raises(InvalidPingError) as raised:
        ping_instant(BUS_IDENTITY, {"tmstmp": value}, poll)

    assert str(raised.value) == message
