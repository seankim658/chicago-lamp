from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_infer.bus_events import BusEventOutput
from lamp_infer.day import DayInference, Workspace
from lamp_schemas import EVENT_COLUMNS
from lamp_storage import LocalStore

DAY = date(2026, 11, 27)
NEXT = date(2026, 11, 28)
# 10 pm on 27 November in Chicago.
START = datetime(2026, 11, 28, 4, 0, tzinfo=UTC)
VERSION = "ddbf306e" + "0" * 56
EVENTS_KEY = "events/bus/2026-11-27.parquet"

Row = dict[str, object]
PutRows = Callable[..., None]
PutServiceDates = Callable[[Sequence[tuple[date, str]]], None]


def at(seconds: int) -> datetime:
    return START + timedelta(seconds=seconds)


def ping(seconds: int, pdist: int, psgld: str = "EMPTY", pid: int = 501) -> Row:
    trip = {"tatripid": "1053", "stsd": DAY.isoformat(), "vid": "8001", "pid": pid, "rt": "22"}
    instant = at(seconds)
    return {"poll_time_utc": instant, "tmstmp_utc": instant, "pdist": pdist, "psgld": psgld, **trip}


def stop(seq: int, pdist: float, pid: int = 501, stpid: str | None = None) -> Row:
    stop_id = f"S{seq}" if stpid is None else stpid
    point = {"pid": pid, "point_list": "pt", "seq": seq, "typ": "S", "stpid": stop_id}
    return {**point, "pdist": pdist}


@pytest.fixture
def infer(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    put_pings: PutRows,
    put_patterns: PutRows,
    put_service_dates: PutServiceDates,
) -> Callable[..., duckdb.DuckDBPyRelation]:
    """Infer DAY from the stops and pings, and return the bus event file it wrote."""

    def run(
        stops: list[Row], *pings: Row, version: str | None = VERSION
    ) -> duckdb.DuckDBPyRelation:
        put_pings(DAY, *pings)
        put_pings(NEXT)
        put_patterns(DAY, *stops)
        put_service_dates([] if version is None else [(DAY, version)])
        output = BusEventOutput(store, "0.0.0")
        assert DayInference(store, Workspace(work_dir), [output]).infer(DAY)
        path = tmp_path / "events.parquet"
        path.write_bytes(store.get(EVENTS_KEY))
        return duckdb.read_parquet(str(path))

    return run


Infer = Callable[..., duckdb.DuckDBPyRelation]

TRIP = (
    ping(0, 0, "EMPTY"),
    ping(30, 20, "HALF_EMPTY"),
    ping(90, 1000, "FULL"),
    ping(150, 2000, "FULL"),
)
STOPS = [stop(1, 0.0), stop(2, 500.0), stop(3, 1500.0)]


def test_a_trip_has_one_event_per_stop_in_the_order_it_passed_them(infer: Infer) -> None:
    events = infer(STOPS, *TRIP)

    columns = (
        "trip_key, stop_sequence, stop_id, "
        "arrival_dt, arrival_method, departure_dt, departure_method"
    )
    assert events.select(columns).fetchall() == [
        ("2026-11-27:1053:8001", 1, "S1", at(0), "observed", at(30), "observed"),
        ("2026-11-27:1053:8001", 2, "S2", at(59), "interpolated", at(59), "interpolated"),
        ("2026-11-27:1053:8001", 3, "S3", at(120), "interpolated", at(120), "interpolated"),
    ]


def test_travel_runs_from_the_previous_departure_and_dwell_only_where_seen(
    infer: Infer,
) -> None:
    events = infer(STOPS, *TRIP)

    assert events.select("travel_time_seconds, dwell_time_seconds").fetchall() == [
        (None, 30),
        (29, None),
        (61, None),
    ]


def test_passenger_load_is_the_last_reported_at_or_before_departure(infer: Infer) -> None:
    events = infer(STOPS, *TRIP)

    assert events.select("passenger_load").fetchall() == [
        ("HALF_EMPTY",),
        ("HALF_EMPTY",),
        ("FULL",),
    ]


def test_a_stop_without_times_breaks_the_travel_times_on_either_side(infer: Infer) -> None:
    # The pings either side of the middle stop are three minutes apart.
    pings = (ping(0, 0), ping(30, 400), ping(210, 1600), ping(240, 2000))
    stops = [stop(1, 200.0), stop(2, 1000.0), stop(3, 1800.0)]

    events = infer(stops, *pings)

    rows = events.select("stop_id, arrival_dt, travel_time_seconds, passenger_load").fetchall()
    assert rows == [
        ("S1", at(15), None, "EMPTY"),
        ("S2", None, None, None),
        ("S3", at(225), None, "EMPTY"),
    ]


def test_a_trip_that_changes_pattern_numbers_its_stops_straight_through(infer: Infer) -> None:
    stops = [stop(1, 500.0), stop(1, 500.0, pid=502, stpid="P1")]
    pings = (ping(0, 0), ping(60, 1000), ping(120, 0, pid=502), ping(180, 1000, pid=502))

    events = infer(stops, *pings)

    rows = events.select("stop_sequence, stop_id, pattern_id, travel_time_seconds").fetchall()
    assert rows == [(1, "S1", "501", None), (2, "P1", "502", 120)]


def test_events_carry_the_bus_route_and_versions_and_leave_gtfs_columns_null(
    infer: Infer,
) -> None:
    events = infer(STOPS, *TRIP)

    columns = (
        "service_date, mode, route_id, vehicle_label, detoured, static_version, "
        "pipeline_version, direction_id, trip_id, parent_station, scheduled_travel_time, "
        "headway_seconds"
    )
    first = events.select(columns).fetchall()[0]
    assert first == (DAY, "bus", "22", "8001", False, VERSION, "0.0.0", *[None] * 5)


def test_a_date_without_a_gtfs_version_has_none_in_its_events(infer: Infer) -> None:
    events = infer(STOPS, *TRIP, version=None)

    assert {version for (version,) in events.select("static_version").fetchall()} == {None}


def test_the_file_has_every_event_column_with_its_declared_type(infer: Infer) -> None:
    events = infer(STOPS, *TRIP)

    assert events.columns == [column.name for column in EVENT_COLUMNS]
    assert [str(kind) for kind in events.types] == [
        column.type.duckdb_type.replace("TIMESTAMPTZ", "TIMESTAMP WITH TIME ZONE")
        for column in EVENT_COLUMNS
    ]


def test_a_date_with_no_trips_writes_an_empty_file_with_every_column(infer: Infer) -> None:
    events = infer(STOPS)

    assert events.columns == [column.name for column in EVENT_COLUMNS]
    assert events.fetchall() == []


def test_inferring_a_date_again_writes_the_same_file(
    infer: Infer, store: LocalStore, work_dir: Path
) -> None:
    infer(STOPS, *TRIP)
    first = store.get(EVENTS_KEY)

    DayInference(store, Workspace(work_dir), [BusEventOutput(store, "0.0.0")]).infer(DAY)

    assert store.get(EVENTS_KEY) == first
