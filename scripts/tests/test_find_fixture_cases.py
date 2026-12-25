import argparse
import io
import json
import re
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pytest
from find_fixture_cases import CaseError, find, parse_pick
from lamp_duck import quote
from lamp_infer.day import DayInference, ModeWork, Workspace
from lamp_infer.rail_day import RailGathering
from lamp_infer.rail_events import RailEventOutput
from lamp_schemas import (
    BUS_PATTERN_TABLE,
    BUS_VEHICLE_TABLE,
    EVENT_COLUMNS,
    SERVICE_DATE_COLUMNS,
    SERVICE_DATES_KEY,
    TRAIN_POSITION_TABLE,
    Feed,
    Mode,
    compacted_key,
    event_key,
    gtfs_table_key,
)
from lamp_schemas.columns import Column
from lamp_storage import LocalStore

DAY = date(2026, 12, 12)
VERSION = "a" * 64
# 9 a.m. in Chicago on DAY.
MORNING = datetime(2026, 12, 12, 15, tzinfo=UTC)
# Midnight in Chicago at the start of DAY.
MIDNIGHT = datetime(2026, 12, 12, 6, tzinfo=UTC)
STATIONS = (1, 2, 3, 4, 5, 6)

# Name and DuckDB type of each column.
Columns = Sequence[tuple[str, str]]
Row = dict[str, object]
# Seconds after a run's start, and the station it is then heading for.
Stops = Sequence[tuple[int, int]]


def columns_of(columns: Sequence[Column]) -> Columns:
    return [(column.name, column.type.duckdb_type) for column in columns]


def parquet(columns: Columns, rows: Sequence[Sequence[object]]) -> bytes:
    definition = ", ".join(f'"{name}" {kind}' for name, kind in columns)
    with TemporaryDirectory() as folder, duckdb.connect() as connection:
        path = Path(folder) / "staged.parquet"
        connection.execute("SET TimeZone = 'UTC'")
        connection.execute(f"CREATE TABLE staged ({definition})")
        if rows:
            marks = ", ".join("?" for _ in columns)
            connection.executemany(f"INSERT INTO staged VALUES ({marks})", rows)  # noqa: S608
        connection.execute(f"COPY staged TO {quote(str(path))} (FORMAT parquet)")
        return path.read_bytes()


def put_rows(store: LocalStore, key: str, columns: Columns, rows: Sequence[Row]) -> None:
    """Store a Parquet file of the rows, with unset fields null."""
    store.put(key, parquet(columns, [[row.get(name) for name, _ in columns] for row in rows]))


def platform(station: int, direction: int) -> str:
    """The made-up line's platform at the station for trains of the direction."""
    return f"3{direction}0{station}"


def put_gtfs(store: LocalStore) -> None:
    """One line of six stations, with a platform each way, and one trip each way."""
    stop_times: list[tuple[str | None, ...]] = [
        (trip_id, str(sequence), platform(station, direction), "09:00:00", "09:00:00", None)
        for trip_id, direction, order in (("out", 0, STATIONS), ("back", 1, STATIONS[::-1]))
        for sequence, station in enumerate(order, start=1)
    ]
    stops: list[tuple[str | None, ...]] = [
        (platform(station, direction), f"4000{station}")
        for station in STATIONS
        for direction in (0, 1)
    ]
    stops += [(f"4000{station}", None) for station in STATIONS]
    tables: dict[str, tuple[tuple[str, ...], list[tuple[str | None, ...]]]] = {
        "routes": (("route_id", "route_type"), [("Blue", "1")]),
        "trips": (
            ("route_id", "direction_id", "trip_id", "service_id", "direction"),
            [("Blue", "0", "out", "s", "South"), ("Blue", "1", "back", "s", "North")],
        ),
        "stop_times": (
            (
                "trip_id",
                "stop_sequence",
                "stop_id",
                "arrival_time",
                "departure_time",
                "stop_headsign",
            ),
            stop_times,
        ),
        "stops": (("stop_id", "parent_station"), stops),
    }
    for table, (names, values) in tables.items():
        columns = [(name, "VARCHAR") for name in names]
        store.put(gtfs_table_key(VERSION, table), parquet(columns, values))


def pings(
    rn: str, start: datetime, stops: Stops, direction: int = 0, destination: str = "Forest Park"
) -> list[Row]:
    return [
        {
            "line": "blue",
            "rn": rn,
            "prdt_utc": start + timedelta(seconds=seconds),
            "poll_time_utc": start + timedelta(seconds=seconds),
            "raw_path": f"raw/{rn}/{seconds}",
            "nextStaId": f"4000{station}",
            "nextStpId": platform(station, direction),
            "destNm": destination,
        }
        for seconds, station in stops
    ]


def steady(stations: Sequence[int], step: int = 60, after: int = 0) -> Stops:
    """Each station in turn, a step of seconds apart, from some seconds after the start."""
    return [(after + step * index, station) for index, station in enumerate(stations)]


# The night before DAY, in its own collection date's file.
NIGHT_BEFORE = pings("501", MIDNIGHT - timedelta(minutes=10), steady((1, 2)))

TRAINS = [
    # A real gap in the pings: five minutes pass while it heads for station 3.
    *pings("101", MORNING, [(0, 1), (60, 2), (120, 3), (420, 4), (480, 5)]),
    # A flicker: it names station 4 too soon and goes back, so station 3 has no
    # time, with more stations than the gap to win a sort by stops.
    *pings("102", MORNING, steady((1, 2, 3, 4, 3, 4, 5, 6))),
    # The run moves to a train behind, which names platform 2 again.
    *pings("201", MORNING, steady((1, 2, 3, 4, 2, 3, 4, 5), step=30)),
    # A look-alike: a long stop, then a new destination at a platform it passed.
    *pings("202", MORNING, steady((1, 2, 3, 4, 5), step=30)),
    *pings("202", MORNING, steady((2, 3, 4, 5, 6), step=30, after=420), destination="O'Hare"),
    # A run that turns back with a new destination.
    *pings("301", MORNING, steady((1, 2, 3, 4, 5))),
    *pings("301", MORNING, steady((4, 3, 2, 1), after=300), direction=1, destination="O'Hare"),
    # A trip from before midnight to after.
    *pings("401", MIDNIGHT + timedelta(days=1, minutes=-3), steady(STATIONS)),
    # The first train after midnight at platform 1, 15 minutes after the one before.
    *pings("502", MIDNIGHT + timedelta(minutes=5), steady((1, 2, 3))),
    # A trip heading out that names the way back's platform at station 2.
    *pings("601", MORNING, [(0, 1)]),
    *pings("601", MORNING, [(60, 2)], direction=1),
    *pings("601", MORNING, steady((3, 4, 5), after=120)),
]


@pytest.fixture
def bucket(tmp_path: Path) -> LocalStore:
    """A store with DAY's rail events inferred from the made-up trains."""
    store = LocalStore(tmp_path / "bucket")
    train_columns = columns_of(TRAIN_POSITION_TABLE.columns)
    put_rows(
        store,
        compacted_key(Feed.TRAIN_POSITIONS, DAY - timedelta(days=1)),
        train_columns,
        NIGHT_BEFORE,
    )
    put_rows(store, compacted_key(Feed.TRAIN_POSITIONS, DAY), train_columns, TRAINS)
    put_rows(store, compacted_key(Feed.TRAIN_POSITIONS, DAY + timedelta(days=1)), train_columns, [])
    services = [(DAY, VERSION, ["s"])]
    store.put(SERVICE_DATES_KEY, parquet(columns_of(SERVICE_DATE_COLUMNS), services))
    put_gtfs(store)
    (tmp_path / "work").mkdir()
    rail = ModeWork(RailGathering(store), [RailEventOutput(store, "0.0.0")])
    assert DayInference(Workspace(tmp_path / "work"), [rail]).infer(DAY)
    return store


def rail_cases(store: LocalStore, picks: dict[str, int] | None = None) -> dict[str, Row]:
    document = find(store, Mode.RAIL, DAY, picks or {}, io.StringIO())
    assert isinstance(document, dict)
    return {case.pop("name"): case for case in document["cases"]}


def run_of(case: Row) -> str:
    return str(case["trip_key"]).split(":")[2]


def test_a_gap_in_the_pings_is_picked_where_two_pings_are_far_apart_not_at_a_flicker(
    bucket: LocalStore,
) -> None:
    assert run_of(rail_cases(bucket)["a gap in the pings"]) == "101"
    with pytest.raises(CaseError, match="has 1 candidates"):
        rail_cases(bucket, {"a gap in the pings": 2})


def test_a_run_moving_to_another_train_is_picked_only_where_no_other_cut_explains_it(
    bucket: LocalStore,
) -> None:
    case = rail_cases(bucket)["a run moving to another train"]

    assert run_of(case) == "201"
    assert run_of({"trip_key": case["next_trip_key"]}) == "201"
    with pytest.raises(CaseError, match="has 1 candidates"):
        rail_cases(bucket, {"a run moving to another train": 2})


def test_a_run_that_changes_destination_is_picked_with_its_next_trip(bucket: LocalStore) -> None:
    case = rail_cases(bucket)["a run that changes destination"]

    assert run_of(case) == "301"
    assert run_of({"trip_key": case["next_trip_key"]}) == "301"


def test_a_trip_past_midnight_and_platforms_that_disagree_are_picked(bucket: LocalStore) -> None:
    cases = rail_cases(bucket)

    assert run_of(cases["a trip past midnight"]) == "401"
    assert run_of(cases["platforms that disagree"]) == "601"
    assert cases["platforms that disagree"]["stop_id"] == platform(2, 1)


def test_a_headway_across_midnight_keeps_both_trains_in_a_window_on_its_line(
    bucket: LocalStore,
) -> None:
    document = find(bucket, Mode.RAIL, DAY, {}, io.StringIO())
    assert isinstance(document, dict)
    case = next(case for case in document["cases"] if case["name"] == "a headway across midnight")

    assert run_of(case) == "502"
    assert case["stop_id"] == platform(1, 0)
    # The arrivals at platform 1 are each half a minute after the runs' first pings.
    previous = MIDNIGHT - timedelta(minutes=10, seconds=-30)
    first = MIDNIGHT + timedelta(minutes=5, seconds=30)
    window = {
        "line": "blue",
        "start": previous - timedelta(minutes=30),
        "end": first + timedelta(minutes=30),
    }
    assert [
        {
            **each,
            "start": datetime.fromisoformat(each["start"]),
            "end": datetime.fromisoformat(each["end"]),
        }
        for each in document["keep"]["windows"]
    ] == [window]


def test_the_cases_file_keeps_every_picked_run_and_lists_each_cases_candidates(
    bucket: LocalStore,
) -> None:
    report = io.StringIO()
    document = find(bucket, Mode.RAIL, DAY, {}, report)
    assert isinstance(document, dict)

    runs = {run["rn"] for run in document["keep"]["runs"]}
    assert runs == {"101", "201", "301", "401", "502", "601"}
    assert "a gap in the pings: 1 candidates, picked 1" in report.getvalue()
    assert "pings 300 s apart at 3003" in report.getvalue()
    json.dumps(document)


def test_a_pick_of_a_case_the_mode_does_not_have_is_refused(bucket: LocalStore) -> None:
    with pytest.raises(CaseError, match="rail has no case named 'a detour'"):
        rail_cases(bucket, {"a detour": 1})


def test_a_missing_train_file_is_refused_by_its_key(bucket: LocalStore) -> None:
    bucket.delete(compacted_key(Feed.TRAIN_POSITIONS, DAY + timedelta(days=1)))

    with pytest.raises(
        CaseError, match=re.escape(compacted_key(Feed.TRAIN_POSITIONS, DAY + timedelta(days=1)))
    ):
        rail_cases(bucket)


@pytest.mark.parametrize("text", ["a gap in the pings", "=2", "a gap=two"])
def test_a_pick_that_names_no_case_and_number_is_refused(text: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError, match="must read 'case name=number'"):
        parse_pick(text)


def test_a_pick_keeps_any_equals_sign_in_the_case_name() -> None:
    assert parse_pick("a = b=3") == ("a = b", 3)


# Bus cases are picked from made-up events, since the cases read only events.
EVENT_TABLE_COLUMNS = columns_of(EVENT_COLUMNS)
EVENING = datetime(2026, 12, 13, 5, 30, tzinfo=UTC)


def bus_trip(
    vid: str,
    times: Sequence[tuple[int, int] | None],
    start: datetime = MORNING,
    tatripid: str | None = None,
    **fields: object,
) -> list[Row]:
    """A bus's trip, with each stop's arrival and departure as seconds after the start, or none."""
    rows = []
    for sequence, stop_times in enumerate(times, start=1):
        arrival = departure = None
        if stop_times is not None:
            arrival = start + timedelta(seconds=stop_times[0])
            departure = start + timedelta(seconds=stop_times[1])
        rows.append(
            {
                "trip_key": f"{DAY}:{tatripid or 't' + vid}:{vid}:{start:%Y%m%dT%H%M%SZ}",
                "vehicle_label": vid,
                "pattern_id": "p1",
                "stop_sequence": sequence,
                "arrival_dt": arrival,
                "departure_dt": departure,
                "detoured": False,
                **fields,
            }
        )
    return rows


def timed(stops: int, step: int = 60) -> list[tuple[int, int] | None]:
    return [(step * index, step * index + 10) for index in range(stops)]


BUS_EVENTS = [
    # A bus with a wholly detoured pattern and a wholly undetoured one, and a
    # look-alike with more stops whose pattern has no detour ID in the files.
    *bus_trip("8001", timed(4), pattern_id="601", detoured=True),
    *bus_trip("8001", timed(4), MORNING + timedelta(hours=1), tatripid="t8001b"),
    *bus_trip("8009", timed(5), pattern_id="602", detoured=True),
    *bus_trip("8009", timed(5), MORNING + timedelta(hours=1), tatripid="t8009b"),
    # Five minutes between stops 2 and 4, so stop 3 has no time.
    *bus_trip("8002", [(0, 10), (60, 70), None, (370, 380), (430, 440)]),
    # The same five minutes untimed, with more stops to win a sort by stops,
    # though its pings came every 30 seconds, as after a jump in position.
    *bus_trip("8008", [(0, 10), (60, 70), None, (370, 380), (430, 440), (490, 500)]),
    # From before midnight to after, a look-alike from the night before, and
    # one with more stops whose pings name the next service date.
    *bus_trip("8003", timed(5, step=600), EVENING),
    *bus_trip("8004", timed(6, step=300), MIDNIGHT - timedelta(minutes=10)),
    *bus_trip("8010", timed(6, step=480), EVENING),
    # Off its route until its fourth stop, and two look-alikes, one that never
    # rejoins and a longer one whose pings were at its first stop, not off route.
    *bus_trip("8005", [None, None, None, (100, 110), (160, 170)], pattern_id="501"),
    *bus_trip("8006", [None, None, None, None, None, None], pattern_id="501"),
    *bus_trip(
        "8007", [None, None, (200, 210), (260, 270), (320, 330), (380, 390)], pattern_id="501"
    ),
]

# Where pattern 501 starts, and a spot 2 miles north of it.
FIRST_STOP = (41.8781, -87.6298)
OFF_ROUTE = ("41.9071", "-87.6298")
AT_FIRST_STOP = ("41.8781", "-87.6298")


def bus_ping(vid: str, seconds: int, place: tuple[str, str] = AT_FIRST_STOP, pid: int = 501) -> Row:
    """A ping of the bus's trip at distance 0 along the pattern, the given seconds after MORNING."""
    return bus_ping_at(vid, MORNING + timedelta(seconds=seconds), place, pid=pid)


def bus_ping_at(
    vid: str, instant: datetime, place: tuple[str, str] = AT_FIRST_STOP, **fields: object
) -> Row:
    """A ping of the bus's trip at distance 0 along pattern 501, on DAY's service date."""
    trip = {"vid": vid, "tatripid": f"t{vid}", "pid": 501, "pdist": 0, "stsd": str(DAY)}
    return {
        "poll_time_utc": instant,
        "tmstmp_utc": instant,
        "lat": place[0],
        "lon": place[1],
        **trip,
        **fields,
    }


def bus_pings(vid: str, seconds: Sequence[int]) -> list[Row]:
    return [bus_ping(vid, each) for each in seconds]


BUS_PINGS = [
    bus_ping("8005", 0, OFF_ROUTE),
    bus_ping("8005", 30, OFF_ROUTE),
    bus_ping("8007", 0, AT_FIRST_STOP),
    bus_ping("8007", 30, AT_FIRST_STOP),
    # Nothing between stop 2's ping and stop 4's.
    *bus_pings("8002", [0, 30, 60, 70, 370, 380, 430, 440]),
    *bus_pings("8008", range(0, 510, 30)),
    bus_ping("8001", 0, pid=601),
    bus_ping("8009", 0, pid=602),
    bus_ping_at("8003", EVENING),
    bus_ping_at("8010", EVENING, stsd=str(DAY + timedelta(days=1))),
]
NO_ROWS: list[Row] = []
# The same trips after midnight, in the next collection date's file.
NEXT_DAY_PINGS = [
    bus_ping_at("8003", EVENING + timedelta(seconds=2400)),
    bus_ping_at("8010", EVENING + timedelta(seconds=2400), stsd=str(DAY + timedelta(days=1))),
]
PATTERN_501 = [
    {
        "poll_time_utc": MORNING - timedelta(hours=1),
        "pid": 501,
        "point_list": "pt",
        "seq": 1,
        "typ": "S",
        "lat": FIRST_STOP[0],
        "lon": FIRST_STOP[1],
        "pdist": 0.0,
    },
]
# Pattern 601 is a detour and 602 is not.
BUS_PATTERNS = [
    *PATTERN_501,
    {"poll_time_utc": MORNING - timedelta(hours=1), "pid": 601, "dtrid": "D1", "seq": 1},
    {"poll_time_utc": MORNING - timedelta(hours=1), "pid": 602, "seq": 1},
]


@pytest.fixture
def bus_bucket(tmp_path: Path) -> LocalStore:
    store = LocalStore(tmp_path / "bucket")
    put_rows(store, event_key(Mode.BUS, DAY), EVENT_TABLE_COLUMNS, BUS_EVENTS)
    vehicles, patterns = (
        columns_of(BUS_VEHICLE_TABLE.columns),
        columns_of(BUS_PATTERN_TABLE.columns),
    )
    days = ((DAY, BUS_PINGS, BUS_PATTERNS), (DAY + timedelta(days=1), NEXT_DAY_PINGS, NO_ROWS))
    for day, pings, points in days:
        put_rows(store, compacted_key(Feed.BUS_VEHICLES, day), vehicles, pings)
        put_rows(store, compacted_key(Feed.BUS_PATTERNS, day), patterns, points)
    return store


def test_each_bus_case_is_picked_by_its_bus_and_trip(bus_bucket: LocalStore) -> None:
    document = find(bus_bucket, Mode.BUS, DAY, {}, io.StringIO())
    assert isinstance(document, dict)

    cases = {case["name"]: (case["vid"], case["tatripid"]) for case in document["cases"]}
    assert cases == {
        "a detour": ("8001", "t8001"),
        "a gap in the pings": ("8002", "t8002"),
        "a trip past midnight": ("8003", "t8003"),
        "a bus off its route": ("8005", "t8005"),
    }
    assert document["keep"] == {"buses": ["8001", "8002", "8003", "8005"]}


def test_a_gap_in_the_bus_pings_is_picked_where_two_pings_are_far_apart_not_after_a_jump(
    bus_bucket: LocalStore,
) -> None:
    report = io.StringIO()
    find(bus_bucket, Mode.BUS, DAY, {}, report)

    assert "a gap in the pings: 1 candidates, picked 1" in report.getvalue()
    assert "pings 300 s apart" in report.getvalue()
    with pytest.raises(CaseError, match="no number 2"):
        find(bus_bucket, Mode.BUS, DAY, {"a gap in the pings": 2}, io.StringIO())


def test_a_detour_is_picked_only_where_its_pattern_has_a_detour_id(
    bus_bucket: LocalStore,
) -> None:
    report = io.StringIO()
    find(bus_bucket, Mode.BUS, DAY, {}, report)

    assert "a detour: 1 candidates, picked 1" in report.getvalue()


def test_a_trip_past_midnight_is_picked_only_where_its_pings_keep_the_date_as_stsd(
    bus_bucket: LocalStore,
) -> None:
    report = io.StringIO()
    find(bus_bucket, Mode.BUS, DAY, {}, report)

    assert "a trip past midnight: 1 candidates, picked 1" in report.getvalue()
