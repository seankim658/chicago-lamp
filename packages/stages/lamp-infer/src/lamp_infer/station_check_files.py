"""The rail events and arrival windows the station check compares observations with.

An observation is read against the rail files of its Chicago date and of the
date before, since a trip belongs to the date its first ping was in and can
run past midnight. Every file must be in storage, since a missing one would
make its observations look like trains inference missed.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
from lamp_duck import quote
from lamp_schemas import CHICAGO, Mode, event_key, rail_arrival_window_key
from lamp_storage import ObjectNotFoundError, Store

from .inputs import MissingInputError
from .observations import Observation
from .station_check import ArrivalWindow, RailEvent, WindowKey

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

# Times come out as milliseconds since the epoch, so no time zone library is needed.
_EVENTS = """
SELECT trip_key, stop_sequence, stop_id, parent_station, route_id, epoch_ms(arrival_dt)
FROM read_parquet({paths})
"""
_WINDOWS = """
SELECT trip_key, stop_sequence, epoch_ms(last_before), epoch_ms(first_after)
FROM read_parquet({paths})
"""


def service_dates_to_read(observations: Iterable[Observation]) -> list[date]:
    """The service dates whose rail files hold every train the observations could be."""
    days: set[date] = set()
    for observation in observations:
        day = observation.observed_at.astimezone(CHICAGO).date()
        days.update({day, day - timedelta(days=1)})
    return sorted(days)


class StationCheckFiles:
    """Downloads rail event and window files into one folder and reads them."""

    def __init__(self, store: Store, connection: duckdb.DuckDBPyConnection, folder: Path) -> None:
        self._store = store
        self._connection = connection
        self._folder = folder

    def events(self, days: Sequence[date]) -> list[RailEvent]:
        paths = [self._download(event_key(Mode.RAIL, day)) for day in days]
        rows = self._connection.execute(_EVENTS.format(paths=_path_list(paths))).fetchall()
        return [
            RailEvent(trip, sequence, stop, station, route, _instant(arrival))
            for trip, sequence, stop, station, route, arrival in rows
        ]

    def windows(self, days: Sequence[date]) -> dict[WindowKey, ArrivalWindow]:
        paths = [self._download(rail_arrival_window_key(day)) for day in days]
        rows = self._connection.execute(_WINDOWS.format(paths=_path_list(paths))).fetchall()
        return {
            (trip, sequence): ArrivalWindow(_instant(before), _instant(after))
            for trip, sequence, before, after in rows
        }

    def _download(self, key: str) -> Path:
        try:
            data = self._store.get(key)
        except ObjectNotFoundError:
            raise MissingInputError(f"{key} is not in storage, so infer its date first") from None
        path = self._folder / key.replace("/", "_")
        path.write_bytes(data)
        return path


def _path_list(paths: Sequence[Path]) -> str:
    # Paths are quoted literals, so nothing is injected.
    return "[" + ", ".join(quote(str(path)) for path in paths) + "]"


def _instant(milliseconds: int | None) -> datetime | None:
    if milliseconds is None:
        return None
    return _EPOCH + timedelta(milliseconds=milliseconds)
