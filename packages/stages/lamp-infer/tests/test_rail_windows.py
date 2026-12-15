from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_infer.day import DayInference, ModeWork, Output, Workspace
from lamp_infer.rail_day import GatheredRailDay, RailGathering
from lamp_infer.rail_events import RailEventOutput
from lamp_infer.rail_windows import RailArrivalWindowOutput
from lamp_schemas import ARRIVAL_WINDOW_COLUMNS
from lamp_storage import LocalStore

BEFORE = date(2026, 11, 26)
DAY = date(2026, 11, 27)
NEXT = date(2026, 11, 28)
# 6 a.m. in Chicago on DAY.
MORNING = datetime(2026, 11, 27, 12, tzinfo=UTC)
EVENTS_KEY = "events/rail/2026-11-27.parquet"
WINDOWS_KEY = "arrival_windows/rail/2026-11-27.parquet"
TRIP_KEY = "2026-11-27:red:801:20261127T120000Z"
STATIONS = {"A": "40001", "B": "40002", "C": "40003", "D": "40004"}

Ping = dict[str, object]
PutRows = Callable[..., None]
PutServiceDates = Callable[[Sequence[tuple[date, str]]], None]
Infer = Callable[..., tuple[duckdb.DuckDBPyRelation, duckdb.DuckDBPyRelation]]


def ping(seconds: int, name: str) -> Ping:
    """A Red Line ping prdt seconds after MORNING, heading for the named station."""
    instant = MORNING + timedelta(seconds=seconds)
    return {
        "line": "red",
        "rn": "801",
        "prdt_utc": instant,
        "poll_time_utc": instant,
        "raw_path": f"raw/801/{seconds}",
        "nextStaId": STATIONS[name],
        "nextStpId": f"3{STATIONS[name][1:]}",
        "destNm": "95th/Dan Ryan",
    }


def at(seconds: int) -> datetime:
    return MORNING + timedelta(seconds=seconds)


# A southbound trip arriving at A, B and C, then heading for D.
TRIP = (ping(0, "A"), ping(30, "B"), ping(70, "C"), ping(100, "D"))


@pytest.fixture
def infer(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    put_trains: PutRows,
    put_positions: PutRows,
    put_service_dates: PutServiceDates,
) -> Infer:
    """Infer DAY from the pings, and return its arrival window file and its event file."""

    def run(*pings: Ping) -> tuple[duckdb.DuckDBPyRelation, duckdb.DuckDBPyRelation]:
        put_trains(BEFORE)
        put_trains(DAY, *pings)
        put_trains(NEXT)
        put_positions(DAY)
        put_positions(NEXT)
        put_service_dates([])
        outputs: list[Output[GatheredRailDay]] = [
            RailEventOutput(store, "0.0.0"),
            RailArrivalWindowOutput(store, "0.0.0"),
        ]
        rail = ModeWork(RailGathering(store), outputs)
        assert DayInference(Workspace(work_dir), [rail]).infer(DAY)
        return _read(store, tmp_path, WINDOWS_KEY), _read(store, tmp_path, EVENTS_KEY)

    return run


def _read(store: LocalStore, folder: Path, key: str) -> duckdb.DuckDBPyRelation:
    path = folder / key.replace("/", "_")
    path.write_bytes(store.get(key))
    return duckdb.read_parquet(str(path))


def test_each_window_holds_the_pings_either_side_of_its_change(infer: Infer) -> None:
    windows, _events = infer(*TRIP)

    rows = windows.select("trip_key, stop_sequence, last_before, first_after").fetchall()
    assert rows == [
        (TRIP_KEY, 1, at(0), at(30)),
        (TRIP_KEY, 2, at(30), at(70)),
        (TRIP_KEY, 3, at(70), at(100)),
    ]


def test_an_event_without_a_time_has_no_window(infer: Infer) -> None:
    # Pings 200 seconds apart leave the arrival at B without a time.
    windows, _events = infer(ping(0, "A"), ping(30, "B"), ping(230, "C"), ping(260, "D"))

    rows = windows.select("stop_sequence, last_before, first_after").fetchall()
    assert rows == [(1, at(0), at(30)), (2, None, None), (3, at(230), at(260))]


def test_windows_name_the_date_s_events_and_each_time_is_its_window_s_midpoint(
    infer: Infer,
) -> None:
    # The run comes back to A after 300 seconds, so its arrival at D has no time, and its
    # pings 31 seconds apart give A a time half a second short of the true midpoint.
    windows, events = infer(*TRIP, ping(400, "A"), ping(431, "B"))

    def keys(relation: duckdb.DuckDBPyRelation) -> list[tuple[object, ...]]:
        return relation.select("trip_key, stop_sequence").order("ALL").fetchall()

    assert keys(windows) == keys(events)
    joined = events.set_alias("e").join(
        windows.set_alias("w"), "e.trip_key = w.trip_key AND e.stop_sequence = w.stop_sequence"
    )
    pairs = joined.select(
        "e.arrival_dt, w.last_before + (w.first_after - w.last_before) / 2"
    ).fetchall()
    assert (None, None) in pairs
    for arrival, midpoint in pairs:
        if arrival is not None:
            assert timedelta(0) <= midpoint - arrival < timedelta(seconds=1)


def test_the_file_has_every_window_column_with_its_declared_type(infer: Infer) -> None:
    windows, _events = infer(*TRIP)

    assert windows.columns == [column.name for column in ARRIVAL_WINDOW_COLUMNS]
    assert [str(kind) for kind in windows.types] == [
        column.type.duckdb_type.replace("TIMESTAMPTZ", "TIMESTAMP WITH TIME ZONE")
        for column in ARRIVAL_WINDOW_COLUMNS
    ]


def test_a_date_with_no_trains_writes_an_empty_file_with_every_column(infer: Infer) -> None:
    windows, _events = infer()

    assert windows.columns == [column.name for column in ARRIVAL_WINDOW_COLUMNS]
    assert windows.fetchall() == []
