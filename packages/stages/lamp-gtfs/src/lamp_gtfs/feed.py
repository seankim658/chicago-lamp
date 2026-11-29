"""What a file must hold to be archived as a GTFS schedule."""

import io
import zipfile

# Files every GTFS feed must have at its top level. A feed must also have
# calendar.txt, calendar_dates.txt or both.
REQUIRED_FILES = ("agency.txt", "routes.txt", "stops.txt", "trips.txt", "stop_times.txt")
CALENDAR_FILES = ("calendar.txt", "calendar_dates.txt")


class InvalidFeedError(ValueError):
    """A file is not a zip, or lacks a file every GTFS feed has."""


def check_feed(data: bytes) -> None:
    """Raise InvalidFeedError unless data opens as a zip holding the core GTFS files."""
    names = _top_level_names(data)
    missing = [name for name in REQUIRED_FILES if name not in names]
    if missing:
        raise InvalidFeedError(f"the GTFS zip lacks {', '.join(missing)}")
    if not any(name in names for name in CALENDAR_FILES):
        raise InvalidFeedError(f"the GTFS zip has neither {' nor '.join(CALENDAR_FILES)}")


def _top_level_names(data: bytes) -> set[str]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return set(archive.namelist())
    except zipfile.BadZipFile as error:
        raise InvalidFeedError(f"the file is not a zip ({len(data)} bytes): {error}") from None
