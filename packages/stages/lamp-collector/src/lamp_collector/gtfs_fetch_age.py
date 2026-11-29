"""A check that the schedule archive's fetch keeps succeeding.

The fetch rewrites its state file only after a success, so the file's
modification time is the time of the last success. CTA keeps only its current
GTFS zip online, so a version published while fetches fail is lost for good.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

# The fetch runs every 6 hours, so this allows three failed runs in a row.
MAX_FETCH_AGE = timedelta(hours=24)


def gtfs_fetch_problem(state_file: Path, now: datetime) -> str | None:
    """Describe what is wrong with the last fetch, or return None when it is recent."""
    try:
        modified = datetime.fromtimestamp(state_file.stat().st_mtime, UTC)
    except FileNotFoundError:
        return f"gtfs: no fetch has succeeded, since {state_file} does not exist"
    except OSError as error:
        return f"gtfs: can't read {state_file}: {error.strerror}"
    if now - modified <= MAX_FETCH_AGE:
        return None
    return f"gtfs: no fetch has succeeded since {modified:%Y-%m-%d %H:%M} UTC"
