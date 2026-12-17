from datetime import UTC, date, datetime

from lamp_publish.dates import recent_dates


def test_the_recent_dates_end_two_days_before_today_in_chicago() -> None:
    # 9 pm on 16 December in Chicago, 17 December in UTC.
    now = datetime(2026, 12, 17, 3, 0, tzinfo=UTC)

    assert recent_dates(now) == [date(2026, 12, 12), date(2026, 12, 13), date(2026, 12, 14)]


def test_the_recent_dates_move_on_at_midnight_in_chicago() -> None:
    # Just after midnight on 17 December in Chicago.
    now = datetime(2026, 12, 17, 6, 1, tzinfo=UTC)

    assert recent_dates(now)[-1] == date(2026, 12, 15)
