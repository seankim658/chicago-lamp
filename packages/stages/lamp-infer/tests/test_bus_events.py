import logging
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_infer.bus_day import BusGathering
from lamp_infer.bus_events import BusEventOutput
from lamp_infer.day import DayInference, ModeWork, Workspace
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
PutGtfs = Callable[..., None]
Gtfs = dict[str, list[tuple[str | None, ...]]]
PutServiceDates = Callable[..., None]

# Every ping and stop here stands at the same spot, so distance along the
# pattern alone decides which stop a ping is at.
PING_PLACE = {"lat": "41.8781", "lon": "-87.6298"}
STOP_PLACE = {"lat": 41.8781, "lon": -87.6298}


def at(seconds: int) -> datetime:
    return START + timedelta(seconds=seconds)


def ping(seconds: int, pdist: int, psgld: str = "EMPTY", pid: int = 501) -> Row:
    trip = {"tatripid": "1053", "stsd": DAY.isoformat(), "vid": "8001", "pid": pid, "rt": "22"}
    instant = at(seconds)
    place = {"pdist": pdist, "psgld": psgld, **PING_PLACE}
    return {"poll_time_utc": instant, "tmstmp_utc": instant, **place, **trip}


def stop(
    seq: int, pdist: float, pid: int = 501, stpid: str | None = None, rtdir: str = "Northbound"
) -> Row:
    stop_id = f"S{seq}" if stpid is None else stpid
    point = {"pid": pid, "rtdir": rtdir, "point_list": "pt", "seq": seq, "typ": "S"}
    return {**point, "stpid": stop_id, "pdist": pdist, **STOP_PLACE}


# A GTFS version with route 22 running north as direction 0 and south as 1,
# the stops the tests use, and a rail route and stop.
GTFS: Gtfs = {
    "routes": [("22", "3"), ("Red", "1")],
    "stops": [("S1",), ("S2",), ("S3",), ("P1",), ("40380",)],
    "trips": [("22", "0", "North"), ("22", "1", "South"), ("Red", "0", "North")],
}


@pytest.fixture
def infer(
    store: LocalStore,
    work_dir: Path,
    tmp_path: Path,
    put_pings: PutRows,
    put_patterns: PutRows,
    put_service_dates: PutServiceDates,
    put_gtfs: PutGtfs,
    put_positions: PutRows,
) -> Callable[..., duckdb.DuckDBPyRelation]:
    """Infer DAY from the stops and pings, and return the bus event file it wrote.

    The date's vehicle positions are those given, and the next date's are none.
    """

    def run(
        stops: list[Row],
        *pings: Row,
        version: str | None = VERSION,
        gtfs: Gtfs = GTFS,
        positions: Sequence[Row] = (),
        services: Sequence[str] = (),
    ) -> duckdb.DuckDBPyRelation:
        put_pings(DAY, *pings)
        put_pings(NEXT)
        put_positions(DAY, *positions)
        put_positions(NEXT)
        put_patterns(DAY, *stops)
        put_service_dates([] if version is None else [(DAY, version)], {DAY: services})
        if version is not None:
            put_gtfs(version, **gtfs)
        output = BusEventOutput(store, "0.0.0")
        assert DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), [output])]).infer(
            DAY
        )
        path = tmp_path / "events.parquet"
        path.write_bytes(store.get(EVENTS_KEY))
        return duckdb.read_parquet(str(path))

    return run


Infer = Callable[..., duckdb.DuckDBPyRelation]

# The key of the trip whose first ping is at START.
TRIP_KEY = "2026-11-27:1053:8001:20261128T040000Z"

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
        (TRIP_KEY, 1, "S1", at(0), "observed", at(30), "observed"),
        (TRIP_KEY, 2, "S2", at(59), "interpolated", at(59), "interpolated"),
        (TRIP_KEY, 3, "S3", at(120), "interpolated", at(120), "interpolated"),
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

    columns = "trip_key, stop_sequence, stop_id, pattern_id, travel_time_seconds"
    rows = events.select(columns).fetchall()
    assert rows == [(TRIP_KEY, 1, "S1", "501", None), (TRIP_KEY, 2, "P1", "502", 120)]


def test_a_trip_that_changes_direction_is_two_trips(infer: Infer) -> None:
    stops = [stop(1, 500.0), stop(1, 500.0, pid=502, stpid="P1", rtdir="Southbound")]
    pings = (ping(0, 0), ping(60, 1000), ping(120, 0, pid=502), ping(180, 1000, pid=502))

    events = infer(stops, *pings)

    rows = events.select("trip_key, stop_sequence, stop_id, travel_time_seconds").fetchall()
    assert rows == [
        (TRIP_KEY, 1, "S1", None),
        ("2026-11-27:1053:8001:20261128T040200Z", 1, "P1", None),
    ]


def test_a_bus_that_runs_its_pattern_again_makes_a_trip_of_each_journey(infer: Infer) -> None:
    # The bus runs 3,000 feet, then waits 20 minutes at the start of its
    # pattern before running it again.
    pings = (ping(0, 0), ping(30, 20), ping(90, 1000), ping(150, 3000))
    again = (ping(1350, 0), ping(1380, 20), ping(1440, 1000), ping(1500, 3000))

    events = infer(STOPS, *pings, *again)

    rows = events.select("trip_key, stop_sequence, arrival_dt, travel_time_seconds").fetchall()
    second = "2026-11-27:1053:8001:20261128T042230Z"
    assert rows == [
        (TRIP_KEY, 1, at(0), None),
        (TRIP_KEY, 2, at(59), 29),
        (TRIP_KEY, 3, at(105), 46),
        (second, 1, at(1350), None),
        (second, 2, at(1409), 29),
        (second, 3, at(1455), 46),
    ]


def test_events_carry_their_gtfs_ids_and_versions_and_leave_trip_columns_null(
    infer: Infer,
) -> None:
    events = infer(STOPS, *TRIP)

    columns = (
        "service_date, mode, route_id, direction_id, stop_id, vehicle_label, detoured, "
        "static_version, pipeline_version, trip_id, parent_station, scheduled_travel_time, "
        "headway_seconds, direction_destination, start_time, scheduled_arrival_time"
    )
    first = events.select(columns).fetchall()[0]
    assert first == (DAY, "bus", "22", 0, "S1", "8001", False, VERSION, "0.0.0", *[None] * 7)


def test_a_route_direction_takes_the_direction_id_of_its_gtfs_direction(infer: Infer) -> None:
    south = [stop(1, 500.0, rtdir="Southbound")]

    events = infer(south, ping(0, 0), ping(60, 1000))

    assert events.select("route_id, direction_id, direction").fetchall() == [("22", 1, "South")]


def test_a_route_gtfs_lacks_has_no_route_or_direction_but_keeps_its_stops(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    pings = [{**each, "rt": "19"} for each in TRIP]

    events = infer(STOPS, *pings)

    rows = events.select("route_id, direction_id, stop_id").fetchall()
    assert rows == [(None, None, "S1"), (None, None, "S2"), (None, None, "S3")]
    assert "3 bus events with no GTFS route among 1 routes" in caplog.text


def test_a_stop_gtfs_lacks_has_no_stop_id_but_keeps_its_times(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    stops = [stop(1, 0.0), stop(2, 500.0, stpid="11514"), stop(3, 1500.0)]

    events = infer(stops, *TRIP)

    rows = events.select("stop_id, arrival_dt").fetchall()
    assert rows == [("S1", at(0)), (None, at(59)), ("S3", at(120))]
    assert "1 with no GTFS stop among 1 stops" in caplog.text


def test_a_route_direction_gtfs_doesnt_name_has_no_direction_id(
    infer: Infer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    east = [stop(1, 500.0, rtdir="Eastbound")]

    events = infer(east, ping(0, 0), ping(60, 1000))

    assert events.select("route_id, direction_id, direction").fetchall() == [("22", None, None)]
    assert "1 with no GTFS direction among 1 route directions" in caplog.text


def test_a_route_direction_whose_trips_have_both_direction_ids_has_neither(
    infer: Infer,
) -> None:
    gtfs = {**GTFS, "trips": [("22", "0", "North"), ("22", "1", "North")]}

    events = infer([stop(1, 500.0)], ping(0, 0), ping(60, 1000), gtfs=gtfs)

    assert events.select("route_id, direction_id").fetchall() == [("22", None)]


def test_a_bus_route_matches_no_gtfs_route_of_another_mode(infer: Infer) -> None:
    pings = [{**each, "rt": "Red"} for each in (ping(0, 0), ping(60, 1000))]

    events = infer([stop(1, 500.0)], *pings)

    assert events.select("route_id, direction_id").fetchall() == [(None, None)]


def test_a_date_without_a_gtfs_version_has_no_gtfs_ids_in_its_events(infer: Infer) -> None:
    events = infer(STOPS, *TRIP, version=None)

    rows = events.select("static_version, route_id, direction_id, stop_id").distinct()
    assert rows.fetchall() == [(None, None, None, None)]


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

    DayInference(
        Workspace(work_dir), [ModeWork(BusGathering(store), [BusEventOutput(store, "0.0.0")])]
    ).infer(DAY)

    assert store.get(EVENTS_KEY) == first


def test_events_that_break_a_rule_are_not_stored_and_the_earlier_file_stays(
    store: LocalStore,
    work_dir: Path,
    put_pings: PutRows,
    put_patterns: PutRows,
    put_service_dates: PutServiceDates,
    put_positions: PutRows,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Two stops at one distance can't be told apart. Every ping near them counts
    # toward the first, so the second is crossed as the bus reaches them,
    # before the bus leaves the first.
    put_pings(DAY, ping(0, 900), ping(60, 1000), ping(120, 1000), ping(180, 1300))
    put_pings(NEXT)
    put_positions(DAY)
    put_positions(NEXT)
    put_patterns(DAY, stop(1, 1000.0), stop(2, 1000.0))
    put_service_dates([(DAY, VERSION)])
    store.put(EVENTS_KEY, b"earlier file")
    inference = DayInference(
        Workspace(work_dir), [ModeWork(BusGathering(store), [BusEventOutput(store, "0.0.0")])]
    )

    assert not inference.infer(DAY)

    assert store.get(EVENTS_KEY) == b"earlier file"
    assert (
        "could not write bus events for service date 2026-11-27: the events break 2 event "
        f"rules: times don't go back as stops go on, broken by 1 row such as {TRIP_KEY} stop 2; "
        f"travel time is not below 0, broken by 1 row such as {TRIP_KEY} stop 2"
    ) in caplog.text


def test_a_departure_carries_the_time_since_the_previous_bus_left_the_stop(
    infer: Infer,
) -> None:
    following = [
        {**each, "vid": "8002", "tatripid": "1054"} for each in (ping(300, 0), ping(360, 1000))
    ]

    events = infer([stop(1, 500.0)], ping(0, 0), ping(60, 1000), *following)

    assert events.select("vehicle_label, headway_seconds").fetchall() == [
        ("8001", None),
        ("8002", 300),
    ]


# A GTFS version like GTFS, with trips on route 22 that the test trip could be
# matched to, a trip on another route, and their stop times. T1 is scheduled a
# minute before the test trip's first stop, T2 stops only at S1, T3 runs the
# same stops just after the next midnight, T4 comes back to S1 at the end, and
# T5 is scheduled at S3 before S2.
MATCH_GTFS: Gtfs = {
    "routes": [*GTFS["routes"], ("X9", "3")],
    "stops": GTFS["stops"],
    "trips": [
        *GTFS["trips"],
        ("22", "0", "North", "T1", "WK"),
        ("22", "0", "North", "T2", "WK"),
        ("22", "0", "North", "T3", "WK"),
        ("22", "0", "North", "T4", "WK"),
        ("22", "0", "North", "T5", "WK"),
        ("X9", "0", "North", "TX", "WK"),
    ],
    "stop_times": [
        ("T1", "1", "21:59:00", "21:59:00", "S1", "Howard"),
        ("T1", "2", "22:00:30", "22:00:30", "S2", "Howard"),
        ("T1", "3", "22:01:30", "22:01:30", "S3", "Howard"),
        ("T2", "1", "22:29:00", "22:29:00", "S1"),
        ("T3", "1", "00:29:00", "00:29:00", "S1"),
        ("T3", "2", "00:30:30", "00:30:30", "S2"),
        ("T3", "3", "00:31:30", "00:31:30", "S3"),
        ("T4", "1", "21:59:00", "21:59:00", "S1"),
        ("T4", "2", "22:00:30", "22:00:30", "S2"),
        ("T4", "3", "22:01:30", "22:01:30", "S3"),
        ("T4", "4", "22:30:00", "22:30:00", "S1"),
        ("T5", "1", "21:59:00", "21:59:00", "S1"),
        ("T5", "2", "22:01:30", "22:01:30", "S2"),
        ("T5", "3", "22:00:30", "22:00:30", "S3"),
        ("TX", "1", "21:59:00", "21:59:00", "S1"),
    ],
}
SCHEDULE_COLUMNS = "trip_id, scheduled_travel_time, arrival_delay_seconds"
TRIP_SCHEDULE_COLUMNS = "start_time, direction_destination, scheduled_arrival_time"
# The test trip against T1: a minute late at S1, then 29 and 30 seconds late.
ON_T1 = [("T1", None, 60), ("T1", 90, 29), ("T1", 60, 30)]
UNMATCHED = [(None, None, None)] * 3


def position(seconds: int, trip_id: str, start_time: str = "21:59:00") -> Row:
    """A GTFS-Realtime position of the test bus naming a trip that starts on DAY."""
    return {
        "vehicle_id": "8001",
        "timestamp_utc": at(seconds),
        "trip_trip_id": trip_id,
        "trip_start_date": "20261127",
        "trip_start_time": start_time,
    }


def test_a_journey_takes_the_trip_most_of_its_bus_positions_name(infer: Infer) -> None:
    # The first position still names the trip before, as CTA's often does.
    positions = [position(0, "T2"), position(60, "T1"), position(120, "T1")]

    events = infer(STOPS, *TRIP, gtfs=MATCH_GTFS, positions=positions)

    assert events.select(SCHEDULE_COLUMNS).fetchall() == ON_T1


def test_positions_outside_the_journey_name_no_trip_for_it(infer: Infer) -> None:
    before = [position(-300, "T2"), position(-240, "T2"), position(-180, "T2")]

    events = infer(STOPS, *TRIP, gtfs=MATCH_GTFS, positions=[*before, position(60, "T1")])

    assert events.select(SCHEDULE_COLUMNS).fetchall() == ON_T1


@pytest.mark.parametrize(
    "positions",
    [
        [position(0, "T1"), position(60, "T2")],
        [position(60, "T9")],
        [position(60, "TX")],
        [position(60, "T2")],
        [],
    ],
    ids=[
        "two trips named equally",
        "trip GTFS lacks",
        "trip of another route",
        "trip stopping at few of its stops",
        "no position",
    ],
)
def test_a_journey_without_a_clear_trip_of_its_route_is_unmatched(
    infer: Infer, positions: list[Row]
) -> None:
    events = infer(STOPS, *TRIP, gtfs=MATCH_GTFS, positions=positions)

    assert events.select(SCHEDULE_COLUMNS).fetchall() == UNMATCHED


def test_a_bus_after_midnight_is_scheduled_on_the_next_date(infer: Infer) -> None:
    # CTA starts this trip at 24:29 on DAY, while the schedule has it at 00:29 on NEXT.
    later = 2 * 3600 + 30 * 60
    pings = [
        ping(later + p_seconds, pdist)
        for p_seconds, pdist in ((0, 0), (30, 20), (90, 1000), (150, 2000))
    ]
    positions = [position(later + 60, "T3", start_time="24:29:00")]

    events = infer(STOPS, *pings, gtfs=MATCH_GTFS, positions=positions)

    assert events.select(SCHEDULE_COLUMNS).fetchall() == [
        ("T3", None, 60),
        ("T3", 90, 29),
        ("T3", 60, 30),
    ]


def test_a_matched_journey_carries_its_trips_start_destination_and_scheduled_arrivals(
    infer: Infer,
) -> None:
    events = infer(STOPS, *TRIP, gtfs=MATCH_GTFS, positions=[position(60, "T1")])

    due = 21 * 3600 + 59 * 60
    assert events.select(TRIP_SCHEDULE_COLUMNS).fetchall() == [
        (due, "Howard", due),
        (due, "Howard", due + 90),
        (due, "Howard", due + 150),
    ]


def test_scheduled_times_after_midnight_count_on_from_the_service_date(infer: Infer) -> None:
    # The schedule lists this trip at 00:29 on NEXT, which is 24:29 counted from DAY.
    later = 2 * 3600 + 30 * 60
    pings = [ping(later, 0), ping(later + 30, 20), ping(later + 90, 1000)]
    positions = [position(later + 30, "T3", start_time="24:29:00")]

    events = infer([stop(1, 0.0)], *pings, gtfs=MATCH_GTFS, positions=positions)

    due = 24 * 3600 + 29 * 60
    assert events.select("start_time, scheduled_arrival_time").fetchall() == [(due, due)]


def test_a_journey_has_the_same_stop_count_in_every_row_with_or_without_times(
    infer: Infer,
) -> None:
    # The bus skips S1, so S1 has no time.
    events = infer(STOPS, ping(0, 200), ping(60, 1000), ping(120, 2000))

    counts = events.aggregate("count(*), min(stop_count), max(stop_count)").fetchall()
    assert counts == [(events.shape[0],) * 3]


def test_a_stop_a_trip_passes_twice_takes_the_stop_time_nearest_its_own(infer: Infer) -> None:
    events = infer(STOPS, *TRIP, gtfs=MATCH_GTFS, positions=[position(60, "T4")])

    assert events.select(SCHEDULE_COLUMNS).fetchall() == [
        ("T4", None, 60),
        ("T4", 90, 29),
        ("T4", 60, 30),
    ]


def test_stops_the_schedule_has_the_other_way_round_have_no_scheduled_travel_time(
    infer: Infer,
) -> None:
    events = infer(STOPS, *TRIP, gtfs=MATCH_GTFS, positions=[position(60, "T5")])

    assert events.select(SCHEDULE_COLUMNS).fetchall() == [
        ("T5", None, 60),
        ("T5", 150, -31),
        ("T5", None, 90),
    ]


def test_a_matched_journeys_stops_carry_their_scheduled_headway(infer: Infer) -> None:
    # T0 is due 10 minutes before T1 at S1 and 8 minutes before it at S2, and never at S3.
    before = ("22", "0", "North", "T0", "WK")
    gtfs = {
        **MATCH_GTFS,
        "trips": [before, ("22", "0", "North", "T1", "WK")],
        "stop_times": [
            ("T0", "1", "21:49:00", "21:49:00", "S1"),
            ("T0", "2", "21:52:30", "21:52:30", "S2"),
            *[row for row in MATCH_GTFS["stop_times"] if row[0] == "T1"],
        ],
    }

    events = infer(STOPS, *TRIP, gtfs=gtfs, positions=[position(60, "T1")], services=["WK"])

    assert events.select("stop_id, scheduled_headway_seconds").fetchall() == [
        ("S1", 600),
        ("S2", 480),
        ("S3", None),
    ]
