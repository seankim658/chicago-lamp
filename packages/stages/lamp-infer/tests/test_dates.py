from datetime import UTC, date, datetime

import pytest
from lamp_infer.dates import UnreadyDateError, check_ready, recent_ready_dates

# 9 pm on 28 November in Chicago, but already 29 November in UTC.
EVENING = datetime(2026, 11, 29, 3, 0, tzinfo=UTC)


def test_the_recent_dates_end_two_days_before_today_in_chicago_oldest_first() -> None:
    assert recent_ready_dates(EVENING) == [
        date(2026, 11, 24),
        date(2026, 11, 25),
        date(2026, 11, 26),
    ]


def test_a_service_date_is_ready_once_the_next_date_has_ended_in_chicago() -> None:
    check_ready(date(2026, 11, 26), EVENING)


@pytest.mark.parametrize("day", [date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 29)])
def test_a_service_date_whose_next_date_has_not_ended_is_not_ready(day: date) -> None:
    with pytest.raises(UnreadyDateError, match=f"service date {day} needs collection date"):
        check_ready(day, EVENING)
