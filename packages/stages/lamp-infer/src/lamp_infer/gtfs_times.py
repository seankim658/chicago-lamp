"""SQL for reading GTFS stop times, which count from noon minus 12 hours on their date.

A GTFS time is hours, minutes and seconds, and the hours can pass 24 for a
trip that runs past midnight. Counting from noon minus 12 hours, rather than
midnight, keeps every time right on the days the clocks change.
"""

from datetime import date

_TIME = r"^[0-9]+:[0-5][0-9]:[0-5][0-9]$"
DAY_SECONDS = 24 * 3600


def gtfs_seconds(time: str) -> str:
    """SQL for a GTFS time's seconds after the start of its date, null when it can't be read."""
    return (
        f"CASE WHEN regexp_matches({time}, '{_TIME}') THEN "
        f"CAST(split_part({time}, ':', 1) AS INTEGER) * 3600 "
        f"+ CAST(split_part({time}, ':', 2) AS INTEGER) * 60 "
        f"+ CAST(split_part({time}, ':', 3) AS INTEGER) END"
    )


def gtfs_service_date(start_date: str, start_time: str, first_seconds: str) -> str:
    """SQL for the date the schedule runs a GTFS-Realtime trip on, or null for an unreadable date.

    CTA dates a bus after midnight by Bus Tracker's 3 a.m. service day and
    writes its start as 24:00 or later, while the schedule lists the trip on
    the next date before 24:00. Such a trip runs on the day after its start
    date. The start date is YYYYMMDD text, the start time a GTFS time, and the
    first seconds the trip's first time in the schedule.
    """
    return (
        f"(CAST(try_strptime({start_date}, '%Y%m%d') AS DATE) "
        f"+ CASE WHEN {gtfs_seconds(start_time)} >= {DAY_SECONDS} "
        f"AND {first_seconds} < {DAY_SECONDS} THEN 1 ELSE 0 END)"
    )


def service_date_seconds(day: date, instant: str) -> str:
    """SQL for an instant's seconds after the start of a service date, negative before it.

    A trip can run on another date in the schedule than the service date it is
    filed under, so its own GTFS time would be a day out here.
    """
    return f"date_diff('second', {gtfs_day_start(f"DATE '{day.isoformat()}'")}, {instant})"


def gtfs_day_start(day: str) -> str:
    """SQL for the instant a date's GTFS times count from, noon minus 12 hours in Chicago."""
    return (
        f"(timezone('America/Chicago', CAST({day} AS TIMESTAMP) + INTERVAL 12 HOUR) "
        "- INTERVAL 12 HOUR)"
    )
