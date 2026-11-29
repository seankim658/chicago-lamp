from datetime import UTC, date, datetime

import pytest
from lamp_compact.dates import UnfinishedDateError, check_finished, recent_finished_dates

# 9 pm on 28 November in Chicago, but already 29 November in UTC.
EVENING = datetime(2026, 11, 29, 3, 0, tzinfo=UTC)


def test_the_recent_dates_are_the_three_before_today_in_chicago_oldest_first() -> None:
    assert recent_finished_dates(EVENING) == [
        date(2026, 11, 25),
        date(2026, 11, 26),
        date(2026, 11, 27),
    ]


def test_yesterday_in_chicago_has_ended() -> None:
    check_finished(date(2026, 11, 27), EVENING)


@pytest.mark.parametrize("day", [date(2026, 11, 28), date(2026, 11, 29)])
def test_today_in_chicago_and_later_have_not_ended(day: date) -> None:
    with pytest.raises(UnfinishedDateError, match=f"{day} has not ended in Chicago yet"):
        check_finished(day, EVENING)
