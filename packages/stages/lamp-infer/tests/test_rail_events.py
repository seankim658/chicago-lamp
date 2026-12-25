import logging
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_infer.day import DayInference, ModeWork, Workspace
from lamp_infer.rail_day import RailGathering
from lamp_infer.rail_events import RailEventOutput
from lamp_schemas import EVENT_COLUMNS
from lamp_storage import LocalStore

BEFORE = date(2026, 11, 26)
DAY = date(2026, 11, 27)
NEXT = date(2026, 11, 28)
# 6 a.m. in Chicago on DAY.
MORNING = datetime(2026, 11, 27, 12, tzinfo=UTC)
VERSION = "ddbf306e" + "0" * 56
EVENTS_KEY = "events/rail/2026-11-27.parquet"
TRIP_KEY = "2026-11-27:red:801:20261127T120000Z"

Ping = dict[str, object]
PutRows = Callable[..., None]
PutServiceDates = Callable[..., None]
Infer = Callable[..., duckdb.DuckDBPyRelation]

# Stations A to D, as GTFS stop IDs, with each one's south and north platform.
STATIONS = {"A": "40001", "B": "40002", "C": "40003", "D": "40004"}
SOUTH = {"A": "30011", "B": "30021", "C": "30031", "D": "30041"}
NORTH = {"A": "30012", "B": "30022", "C": "30032", "D": "30042"}

# A Red Line whose southbound trips are direction 1 and northbound trips
# direction 0. Northbound trips start from C's south platform, so trips of both
# directions stop there.
GTFS: dict[str, list[tuple[str | None, ...]]] = {
    "routes": [("Red", "1")],
    "stops": [
        *[(station, None) for station in STATIONS.values()],
        *[(SOUTH[name], STATIONS[name]) for name in "ABC"],
        *[(NORTH[name], STATIONS[name]) for name in "AB"],
    ],
    "trips": [("Red", "1", "South", "south"), ("Red", "0", "North", "north")],
    "stop_times": [
        ("south", "1", None, None, SOUTH["A"]),
        ("south", "2", None, None, SOUTH["B"]),
        ("south", "3", None, None, SOUTH["C"]),
        ("north", "1", None, None, SOUTH["C"]),
        ("north", "2", None, None, NORTH["B"]),
        ("north", "3", None, None, NORTH["A"]),
    ],
}


def ping(seconds: int, name: str, platform: str | None = None, rn: str = "801") -> Ping:
    """A Red Line ping prdt seconds after MORNING, heading for the named station."""
    instant = MORNING + timedelta(seconds=seconds)
    return {
        "line": "red",
        "rn": rn,
        "prdt_utc": instant,
        "poll_time_utc": instant,
        "raw_path": f"raw/{rn}/{seconds}",
        "nextStaId": STATIONS[name],
        "nextStpId": SOUTH[name] if platform is None else platform,
        "destNm": "95th/Dan Ryan",
    }


def at(seconds: int) -> datetime:
    return MORNING + timedelta(seconds=seconds)


# A southbound trip arriving at A, B and C, then heading for D.
TRIP = (ping(0, "A"), ping(30, "B"), ping(70, "C"), ping(100, "D"))


def rail_inference(store: LocalStore, work_dir: Path) -> DayInference:
    rail = ModeWork(RailGathering(store), [RailEventOutput(store, "0.0.0")])
    return DayInference(Workspace(work_dir), [rail])


@pytest.fixture
def infer(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    put_trains: PutRows,
    put_service_dates: PutServiceDates,
    put_gtfs: PutRows,
    put_positions: PutRows,
) -> Infer:
    """Infer DAY from the pings, and return the rail event file it wrote.

    The date's vehicle positions are those given, and the next date's are none.
    """

    def run(
        *pings: Ping,
        version: str | None = VERSION,
        gtfs: dict[str, list[tuple[str | None, ...]]] = GTFS,
        positions: Sequence[Ping] = (),
        services: Sequence[str] = (),
    ) -> duckdb.DuckDBPyRelation:
        put_trains(BEFORE)
        put_trains(DAY, *pings)
        put_trains(NEXT)
        put_service_dates([] if version is None else [(DAY, version)], {DAY: services})
        if version is not None:
            put_gtfs(version, **gtfs)
        put_positions(DAY, *positions)
        put_positions(NEXT)
        assert rail_inference(store, work_dir).infer(DAY)
        path = tmp_path / "events.parquet"
        path.write_bytes(store.get(EVENTS_KEY))
        return duckdb.read_parquet(str(path))

    return run


def test_a_trip_has_one_event_per_station_it_arrived_at_in_order(infer: Infer) -> None:
    events = infer(*TRIP)

    rows = events.select(
        "trip_key, stop_sequence, stop_id, parent_station, arrival_dt, arrival_method"
    ).fetchall()
    assert rows == [
        (TRIP_KEY, 1, SOUTH["A"], STATIONS["A"], at(15), "poll_change"),
        (TRIP_KEY, 2, SOUTH["B"], STATIONS["B"], at(50), "poll_change"),
        (TRIP_KEY, 3, SOUTH["C"], STATIONS["C"], at(85), "poll_change"),
    ]


def test_travel_time_runs_from_arrival_to_arrival(infer: Infer) -> None:
    events = infer(*TRIP)

    assert events.select("travel_time_seconds").fetchall() == [(None,), (35,), (35,)]


def test_an_arrival_without_a_time_breaks_the_travel_times_on_either_side(
    infer: Infer,
) -> None:
    # Pings 200 seconds apart leave the arrival at B without a time.
    events = infer(ping(0, "A"), ping(30, "B"), ping(230, "C"), ping(260, "D"))

    rows = events.select("arrival_dt, travel_time_seconds").fetchall()
    assert rows == [(at(15), None), (None, None), (at(245), None)]


def test_events_carry_their_ids_and_versions_and_leave_bus_and_departure_columns_null(
    infer: Infer,
) -> None:
    events = infer(*TRIP)

    assert events.select(
        "service_date, mode, route_id, vehicle_label, static_version, pipeline_version"
    ).distinct().fetchall() == [(DAY, "rail", "Red", "801", VERSION, "0.0.0")]
    left_null = (
        "trip_id, pattern_id, departure_dt, departure_method, dwell_time_seconds, "
        "scheduled_travel_time, passenger_load, detoured, direction_destination, start_time, "
        "scheduled_arrival_time"
    )
    assert events.select(left_null).distinct().fetchall() == [(None,) * 11]


def test_a_trip_takes_the_direction_of_its_one_way_platforms(infer: Infer) -> None:
    events = infer(*TRIP)

    # C's south platform is used both ways, so only A's and B's count.
    assert events.select("direction_id, direction").distinct().fetchall() == [(1, "South")]


def test_a_direction_the_schedule_only_numbers_has_no_name(infer: Infer) -> None:
    trips = [("Red", "1", "0", "south"), ("Red", "0", "0", "north")]

    events = infer(*TRIP, gtfs={**GTFS, "trips": trips})

    assert events.select("direction_id, direction").distinct().fetchall() == [(1, None)]


def test_a_trip_takes_the_direction_most_of_its_platforms_give(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    # Two southbound platforms and one northbound one, as at a station using either track.
    events = infer(
        ping(0, "A"),
        ping(30, "B"),
        ping(60, "C"),
        ping(90, "A", platform=NORTH["A"]),
        ping(120, "D"),
    )

    assert events.select("direction_id").distinct().fetchall() == [(1,)]
    assert "1 trips took the direction most of their platforms give" in caplog.text


def test_a_trip_whose_platforms_tie_has_no_direction(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    events = infer(ping(0, "A"), ping(30, "B", platform=NORTH["B"]), ping(60, "C"))

    assert events.select("direction_id").distinct().fetchall() == [(None,)]
    assert (
        "2 with no GTFS direction, from 0 trips with no platform of one direction and 1 whose"
        in (caplog.text)
    )
    assert "0 trips took the direction most of their platforms give" in caplog.text


def test_a_trip_with_only_two_way_platforms_has_no_direction(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    events = infer(ping(0, "C"), ping(30, "D"))

    assert events.select("direction_id").fetchall() == [(None,)]
    assert "from 1 trips with no platform of one direction and 0 whose" in caplog.text


def test_a_platform_gtfs_lacks_has_no_stop_id_but_keeps_its_time(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    events = infer(ping(0, "A", platform="39999"), ping(30, "B"), ping(60, "C"))

    rows = events.select("stop_id, parent_station, arrival_dt").fetchall()
    assert rows == [(None, None, at(15)), (SOUTH["B"], STATIONS["B"], at(45))]
    assert "1 with no GTFS platform among 1 platforms" in caplog.text


def test_a_date_without_a_gtfs_version_has_no_gtfs_ids_in_its_events(infer: Infer) -> None:
    events = infer(*TRIP, version=None)

    rows = events.select(
        "static_version, route_id, direction_id, stop_id, parent_station, headway_seconds"
    ).distinct()
    assert rows.fetchall() == [(None,) * 6]


def test_an_arrival_carries_the_time_since_the_train_before_at_its_platform(
    infer: Infer,
) -> None:
    following = (
        ping(300, "A", rn="802"),
        ping(330, "B", rn="802"),
        ping(370, "C", rn="802"),
        ping(400, "D", rn="802"),
    )

    events = infer(*TRIP, *following)

    rows = events.select("vehicle_label, stop_sequence, headway_seconds").fetchall()
    assert rows == [
        ("801", 1, None),
        ("801", 2, None),
        ("801", 3, None),
        ("802", 1, 300),
        ("802", 2, 300),
        ("802", 3, 300),
    ]


def test_a_trip_of_the_date_before_has_no_events_but_gives_the_next_train_a_headway(
    infer: Infer,
) -> None:
    # A trip starting at 11:59 p.m. the night before, in the service date's file.
    start = -int((MORNING - datetime(2026, 11, 27, 5, 59, tzinfo=UTC)).total_seconds())
    late = (ping(start, "A", rn="800"), ping(start + 30, "B", rn="800"))
    following = (ping(start + 300, "A", rn="801"), ping(start + 330, "B", rn="801"))

    events = infer(*late, *following)

    rows = events.select("vehicle_label, stop_sequence, headway_seconds").fetchall()
    assert rows == [("801", 1, 300)]


def test_the_file_has_every_event_column_with_its_declared_type(infer: Infer) -> None:
    events = infer(*TRIP)

    assert events.columns == [column.name for column in EVENT_COLUMNS]
    assert [str(kind) for kind in events.types] == [
        column.type.duckdb_type.replace("TIMESTAMPTZ", "TIMESTAMP WITH TIME ZONE")
        for column in EVENT_COLUMNS
    ]


def test_a_date_with_no_trains_writes_an_empty_file_with_every_column(infer: Infer) -> None:
    events = infer()

    assert events.columns == [column.name for column in EVENT_COLUMNS]
    assert events.fetchall() == []


def test_inferring_a_date_again_writes_the_same_file(
    infer: Infer, store: LocalStore, work_dir: Path
) -> None:
    infer(*TRIP)
    first = store.get(EVENTS_KEY)

    rail_inference(store, work_dir).infer(DAY)

    assert store.get(EVENTS_KEY) == first


# GTFS with a timed southbound trip, S1, due at A, B and C a quarter minute
# before the test trip arrives at A and then 30 seconds apart.
MATCH_GTFS = {
    **GTFS,
    "trips": [*GTFS["trips"], ("Red", "1", "South", "S1")],
    "stop_times": [
        *GTFS["stop_times"],
        ("S1", "1", "06:00:00", "06:00:00", SOUTH["A"], "Loop"),
        ("S1", "2", "06:00:30", "06:00:30", SOUTH["B"], "95th/Dan Ryan"),
        ("S1", "3", "06:01:00", "06:01:00", SOUTH["C"], ""),
    ],
}
SCHEDULE_COLUMNS = "trip_id, scheduled_travel_time, arrival_delay_seconds"


def position(seconds: int, trip_id: str = "S1", route_id: str = "Red") -> Ping:
    """A GTFS-Realtime position of run 801 naming a trip that starts on DAY."""
    return {
        "vehicle_id": "801",
        "timestamp_utc": at(seconds),
        "trip_trip_id": trip_id,
        "trip_route_id": route_id,
        "trip_start_date": "20261127",
        "trip_start_time": "06:00:00",
    }


def test_a_trip_takes_the_trip_most_of_its_run_positions_name(infer: Infer) -> None:
    positions = [position(20, "north"), position(40), position(80)]

    events = infer(*TRIP, gtfs=MATCH_GTFS, positions=positions)

    # Arrival to arrival, and 15, 20 and 25 seconds late.
    assert events.select(SCHEDULE_COLUMNS).fetchall() == [
        ("S1", None, 15),
        ("S1", 30, 20),
        ("S1", 30, 25),
    ]


def test_a_matched_trip_carries_its_start_last_sign_and_scheduled_arrivals(infer: Infer) -> None:
    events = infer(*TRIP, gtfs=MATCH_GTFS, positions=[position(40)])

    # The trip's sign changes at B, and C has none.
    start = 6 * 3600
    columns = "start_time, stop_count, direction_destination, scheduled_arrival_time"
    assert events.select(columns).fetchall() == [
        (start, 3, "95th/Dan Ryan", start),
        (start, 3, "95th/Dan Ryan", start + 30),
        (start, 3, "95th/Dan Ryan", start + 60),
    ]


def test_a_train_due_before_midnight_and_first_seen_after_it_has_negative_scheduled_times(
    infer: Infer,
) -> None:
    stop_times = [
        *GTFS["stop_times"],
        ("S1", "1", "23:55:00", "23:55:00", SOUTH["A"]),
        ("S1", "2", "23:55:30", "23:55:30", SOUTH["B"]),
        ("S1", "3", "24:01:00", "24:01:00", SOUTH["C"]),
    ]
    midnight = -6 * 3600
    pings = [ping(midnight + 60 + 30 * place, name) for place, name in enumerate("ABCD")]
    named = {**position(midnight + 100), "trip_start_date": "20261126"}

    events = infer(*pings, gtfs={**MATCH_GTFS, "stop_times": stop_times}, positions=[named])

    assert events.select("start_time, scheduled_arrival_time").fetchall() == [
        (-300, -300),
        (-300, -270),
        (-300, 60),
    ]


def test_the_same_run_number_on_another_line_names_no_trip(infer: Infer) -> None:
    positions = [position(40, route_id="Blue"), position(80, route_id="Blue")]

    events = infer(*TRIP, gtfs=MATCH_GTFS, positions=positions)

    assert events.select(SCHEDULE_COLUMNS).fetchall() == [(None, None, None)] * 3


def test_an_arrival_without_a_time_has_no_delay_but_keeps_its_scheduled_time(
    infer: Infer,
) -> None:
    pings = (ping(0, "A"), ping(30, "B"), ping(230, "C"), ping(260, "D"))

    events = infer(*pings, gtfs=MATCH_GTFS, positions=[position(100)])

    assert events.select(SCHEDULE_COLUMNS).fetchall() == [
        ("S1", None, 15),
        ("S1", 30, None),
        ("S1", 30, 185),
    ]


def test_a_trip_named_for_a_run_that_stops_at_few_of_its_platforms_names_no_trip(
    infer: Infer,
) -> None:
    # The northbound trip shares only C's south platform with the southbound run.
    positions = [position(40, "north"), position(80, "north")]

    events = infer(*TRIP, gtfs=MATCH_GTFS, positions=positions)

    assert events.select(SCHEDULE_COLUMNS).fetchall() == [(None, None, None)] * 3


def test_a_matched_trips_stations_carry_their_scheduled_headway(infer: Infer) -> None:
    gtfs = {
        **MATCH_GTFS,
        "trips": [
            *GTFS["trips"],
            ("Red", "1", "South", "S0", "WK"),
            ("Red", "1", "South", "S1", "WK"),
        ],
        "stop_times": [
            *MATCH_GTFS["stop_times"],
            ("S0", "1", "05:52:00", "05:52:00", SOUTH["A"]),
            ("S0", "2", "05:53:00", "05:53:00", SOUTH["B"]),
        ],
    }

    events = infer(*TRIP, gtfs=gtfs, positions=[position(40)], services=["WK"])

    assert events.select("stop_id, scheduled_headway_seconds").fetchall() == [
        (SOUTH["A"], 480),
        (SOUTH["B"], 450),
        (SOUTH["C"], None),
    ]
