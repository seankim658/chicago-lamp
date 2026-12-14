"""SQL for reading GTFS stop times, which count from noon minus 12 hours on their date.

A GTFS time is hours, minutes and seconds, and the hours can pass 24 for a
trip that runs past midnight. Counting from noon minus 12 hours, rather than
midnight, keeps every time right on the days the clocks change.
"""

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


def gtfs_day_start(day: str) -> str:
    """SQL for the instant a date's GTFS times count from, noon minus 12 hours in Chicago."""
    return (
        f"(timezone('America/Chicago', CAST({day} AS TIMESTAMP) + INTERVAL 12 HOUR) "
        "- INTERVAL 12 HOUR)"
    )
