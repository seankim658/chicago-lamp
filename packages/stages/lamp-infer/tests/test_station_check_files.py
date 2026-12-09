import re
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest
from lamp_infer.inputs import MissingInputError
from lamp_infer.observations import Observation
from lamp_infer.station_check import ArrivalWindow, RailEvent
from lamp_infer.station_check_files import StationCheckFiles, service_dates_to_read
from lamp_schemas import Mode, event_key, rail_arrival_window_key
from lamp_storage import LocalStore

DAY = date(2026, 12, 7)
ARRIVAL = datetime(2026, 12, 7, 18, 0, 30, 500000, tzinfo=UTC)


def _observation(observed_at: datetime) -> Observation:
    return Observation(
        "00000000-0000-4000-8000-000000000001", "30074", None, observed_at, 0, observed_at
    )


@pytest.fixture
def files(store: LocalStore, work_dir: Path) -> Iterator[StationCheckFiles]:
    with duckdb.connect() as connection:
        yield StationCheckFiles(store, connection, work_dir)


def test_an_observation_is_read_against_its_chicago_date_and_the_date_before() -> None:
    # 9 pm on 7 December in Chicago, already 8 December in UTC.
    evening = _observation(datetime(2026, 12, 8, 3, 0, tzinfo=UTC))
    morning = _observation(datetime(2026, 12, 9, 14, 0, tzinfo=UTC))

    days = service_dates_to_read([evening, morning])

    assert days == [date(2026, 12, 6), date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9)]


def test_no_observations_need_no_dates() -> None:
    assert service_dates_to_read([]) == []


def test_events_are_read_with_their_instants_and_null_times_kept(
    files: StationCheckFiles, put_rail_events: Callable[..., None]
) -> None:
    timed = {
        "trip_key": "a",
        "stop_sequence": 3,
        "stop_id": "30074",
        "parent_station": "40380",
        "route_id": "Brn",
        "arrival_dt": ARRIVAL,
    }
    put_rail_events(DAY, timed, {"trip_key": "a", "stop_sequence": 4})

    events = files.events([DAY])

    assert sorted(events, key=lambda event: event.stop_sequence) == [
        RailEvent("a", 3, "30074", "40380", "Brn", ARRIVAL),
        RailEvent("a", 4, None, None, None, None),
    ]


def test_events_of_several_dates_are_read_together(
    files: StationCheckFiles, put_rail_events: Callable[..., None]
) -> None:
    put_rail_events(DAY, {"trip_key": "a", "stop_sequence": 1})
    put_rail_events(date(2026, 12, 8), {"trip_key": "b", "stop_sequence": 1})

    events = files.events([DAY, date(2026, 12, 8)])

    assert sorted(event.trip_key for event in events) == ["a", "b"]


def test_windows_are_found_by_their_events_trip_key_and_stop_sequence(
    files: StationCheckFiles, put_arrival_windows: Callable[..., None]
) -> None:
    before = datetime(2026, 12, 7, 18, 0, 10, tzinfo=UTC)
    after = datetime(2026, 12, 7, 18, 0, 51, tzinfo=UTC)
    put_arrival_windows(
        DAY,
        {"trip_key": "a", "stop_sequence": 3, "last_before": before, "first_after": after},
        {"trip_key": "a", "stop_sequence": 4},
    )

    windows = files.windows([DAY])

    assert windows == {
        ("a", 3): ArrivalWindow(before, after),
        ("a", 4): ArrivalWindow(None, None),
    }


def test_a_missing_event_file_is_named(files: StationCheckFiles) -> None:
    key = re.escape(event_key(Mode.RAIL, DAY))

    with pytest.raises(MissingInputError, match=f"{key} is not in storage"):
        files.events([DAY])


def test_a_missing_window_file_is_named(files: StationCheckFiles) -> None:
    key = re.escape(rail_arrival_window_key(DAY))

    with pytest.raises(MissingInputError, match=f"{key} is not in storage"):
        files.windows([DAY])
