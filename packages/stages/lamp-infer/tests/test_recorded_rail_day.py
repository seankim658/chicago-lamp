"""Rail inference on a recorded service date, cut down to the real trains of each hard case.

The recording is CTA data, so it stays outside the repository, under
infer/rail/2026-12-12 in the fixture folder, and these tests skip when it is
absent. It holds every file rail inference reads, under its usual key, cut down
by scripts/record_inference_day.py, and a cases.json that names the trip picked
for each case. A case whose events can't say why it is what it is, such as an
arrival with no time, is checked against the recorded train pings as well. Trip
coverage is checked against the recorded schedule, which holds every rail trip.
"""

import json
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import pytest
from lamp_duck import quote
from lamp_infer.day import DayInference, ModeWork, Output, Workspace
from lamp_infer.rail_day import GatheredRailDay, RailGathering
from lamp_infer.rail_events import RailEventOutput
from lamp_infer.rail_gtfs import RAIL_ROUTE_TYPE
from lamp_infer.rail_trip_coverage import YELLOW_LINE, RailTripCoverageOutput
from lamp_infer.rail_windows import RailArrivalWindowOutput
from lamp_schemas import (
    SERVICE_DATES_KEY,
    Feed,
    Mode,
    compacted_key,
    event_key,
    gtfs_table_key,
    rail_arrival_window_key,
    trip_coverage_key,
)
from lamp_storage import LocalStore

RECORDED_DAY = date(2026, 12, 12)
CASES_FILE = "cases.json"
CHICAGO = ZoneInfo("America/Chicago")
# Arrivals between pings further apart than this have no time.
GAP_SECONDS = 120
# A longer wait between two pings of a run starts a new trip.
OUT_OF_SERVICE = timedelta(minutes=30)
# A change of destination from this one doesn't start a new trip.
LOOP_DESTINATION = "Loop"


@dataclass(frozen=True)
class Case:
    trip_key: str
    next_trip_key: str | None
    stop_id: str | None


@dataclass(frozen=True)
class Event:
    sequence: int
    stop_id: str
    direction_id: int | None
    arrival: datetime | None
    headway_seconds: int | None

    @property
    def timed(self) -> bool:
        return self.arrival is not None


@dataclass(frozen=True)
class Ping:
    instant: datetime
    station: str
    platform: str | None
    destination: str | None


@dataclass(frozen=True)
class RecordedDay:
    inferred: bool
    folder: Path
    store: LocalStore
    events: duckdb.DuckDBPyConnection
    cases: dict[str, Case]

    def trip(self, trip_key: str) -> list[Event]:
        """Return the trip's events in order, failing when it has none."""
        rows = self.events.execute(_TRIP_EVENTS, [trip_key]).fetchall()
        assert rows, f"{trip_key} should have events"
        return [Event(*row) for row in rows]

    def case_trip(self, case_name: str) -> list[Event]:
        return self.trip(self.cases[case_name].trip_key)

    def next_trip(self, case_name: str) -> list[Event]:
        next_trip_key = self.cases[case_name].next_trip_key
        assert next_trip_key is not None, f"{case_name} should name its next trip"
        return self.trip(next_trip_key)

    def case_stop(self, case_name: str) -> str:
        stop_id = self.cases[case_name].stop_id
        assert stop_id is not None, f"{case_name} should name its stop"
        return stop_id

    def run_pings(self, trip_key: str) -> list[Ping]:
        """Every ping of the trip's run in the recorded train files that names a station."""
        _, line, rn, _ = trip_key.split(":")
        rows = self.events.execute(_RUN_PINGS, [line, rn]).fetchall()
        return [Ping(*row) for row in rows]

    def cut_before(self, case_name: str) -> tuple[Ping, Ping]:
        """The last ping before the case's next trip, and that trip's first ping."""
        next_trip_key = self.cases[case_name].next_trip_key
        assert next_trip_key is not None, f"{case_name} should name its next trip"
        stamp = next_trip_key.split(":")[3]
        start = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        pings = self.run_pings(next_trip_key)
        instants = [ping.instant for ping in pings]
        assert start in instants, f"{next_trip_key} should start at a ping of its run"
        index = instants.index(start)
        assert index > 0, f"{next_trip_key} should follow a ping of its run"
        return pings[index - 1], pings[index]


# Each ping once, as its first poll saw it, since a ping polled on both sides
# of midnight is in two collection dates' files.
_RUN_PINGS = (
    'SELECT prdt_utc, "nextStaId", nullif("nextStpId", \'\'), "destNm" FROM pings '
    "WHERE line = ? AND rn = ? AND prdt_utc IS NOT NULL AND nullif(\"nextStaId\", '') IS NOT NULL "
    "QUALIFY row_number() OVER (PARTITION BY prdt_utc ORDER BY poll_time_utc) = 1 "
    "ORDER BY prdt_utc"
)

_TRIP_EVENTS = (
    "SELECT stop_sequence, stop_id, direction_id, arrival_dt, headway_seconds FROM events "
    "WHERE trip_key = ? ORDER BY stop_sequence"
)


@pytest.fixture(scope="module")
def recorded(cta_fixtures: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[RecordedDay]:
    """Infer the recorded date's rail events into a copy of its store, once for every test here."""
    folder = cta_fixtures / "infer" / "rail" / RECORDED_DAY.isoformat()
    if not folder.is_dir():
        pytest.skip(
            f"no recorded rail service date, unpack it into infer/rail/{RECORDED_DAY} of the "
            "fixtures"
        )
    root = tmp_path_factory.mktemp("recorded-rail")
    shutil.copytree(folder, root / "store", ignore=shutil.ignore_patterns(CASES_FILE))
    (root / "work").mkdir()
    store = LocalStore(root / "store")
    outputs: list[Output[GatheredRailDay]] = [
        RailEventOutput(store, "0.0.0"),
        RailArrivalWindowOutput(store, "0.0.0"),
        RailTripCoverageOutput(store, "0.0.0"),
    ]
    rail = ModeWork(RailGathering(store), outputs)
    inferred = DayInference(Workspace(root / "work"), [rail]).infer(RECORDED_DAY)
    connection = duckdb.connect()
    connection.execute("SET TimeZone = 'UTC'")
    dates = (RECORDED_DAY - timedelta(days=1), RECORDED_DAY, RECORDED_DAY + timedelta(days=1))
    trains = ", ".join(
        quote(str(root / "store" / compacted_key(Feed.TRAIN_POSITIONS, each))) for each in dates
    )
    # The paths are quoted literals, so nothing is injected.
    connection.execute(f"CREATE TABLE pings AS SELECT * FROM read_parquet([{trains}])")  # noqa: S608
    if inferred:
        events = root / "store" / event_key(Mode.RAIL, RECORDED_DAY)
        # The path is a quoted literal, so nothing is injected.
        source = f"read_parquet({quote(str(events))})"
        connection.execute(f"CREATE TABLE events AS SELECT * FROM {source}")  # noqa: S608
        windows = root / "store" / rail_arrival_window_key(RECORDED_DAY)
        source = f"read_parquet({quote(str(windows))})"
        connection.execute(f"CREATE TABLE windows AS SELECT * FROM {source}")  # noqa: S608
        coverage = root / "store" / trip_coverage_key(Mode.RAIL, RECORDED_DAY)
        source = f"read_parquet({quote(str(coverage))})"
        connection.execute(f"CREATE TABLE coverage AS SELECT * FROM {source}")  # noqa: S608
    cases = _read_cases(folder / CASES_FILE)
    yield RecordedDay(inferred, root / "store", store, connection, cases)
    connection.close()


def _read_cases(path: Path) -> dict[str, Case]:
    cases = json.loads(path.read_text())["cases"]
    return {
        case["name"]: Case(case["trip_key"], case.get("next_trip_key"), case.get("stop_id"))
        for case in cases
    }


def chicago_date(instant: datetime | None) -> date:
    assert instant is not None
    return instant.astimezone(CHICAGO).date()


def test_a_recorded_rail_day_infers_its_events_past_every_invariant(
    recorded: RecordedDay,
) -> None:
    assert recorded.inferred
    assert recorded.store.exists(event_key(Mode.RAIL, RECORDED_DAY))


def test_every_recorded_rail_event_has_one_window_and_each_time_is_its_midpoint(
    recorded: RecordedDay,
) -> None:
    counts = recorded.events.execute(
        "SELECT count(*), count(w.trip_key), "
        "count(*) FILTER (WHERE (e.arrival_dt IS NULL) <> (w.last_before IS NULL)), "
        "count(*) FILTER (WHERE e.arrival_dt IS NOT NULL AND NOT ("
        "  w.last_before + (w.first_after - w.last_before) / 2 - e.arrival_dt "
        "  BETWEEN INTERVAL 0 SECOND AND INTERVAL 999 MILLISECOND)) "
        "FROM events e LEFT JOIN windows w USING (trip_key, stop_sequence)"
    ).fetchone()
    window_rows = recorded.events.execute("SELECT count(*) FROM windows").fetchone()

    assert counts is not None
    assert window_rows is not None
    events, matched, timed_without_window, off_midpoint = counts
    assert (matched, window_rows[0]) == (events, events)
    assert (timed_without_window, off_midpoint) == (0, 0)


def test_every_recorded_rail_event_has_a_gtfs_route_platform_and_direction(
    recorded: RecordedDay,
) -> None:
    missing = recorded.events.execute(
        "SELECT count(*) FROM events "
        "WHERE route_id IS NULL OR stop_id IS NULL OR direction_id IS NULL"
    ).fetchall()

    assert missing == [(0,)]


def test_a_run_that_changes_destination_ends_one_trip_and_starts_the_next_the_other_way(
    recorded: RecordedDay,
) -> None:
    trip = recorded.case_trip("a run that changes destination")
    following = recorded.next_trip("a run that changes destination")

    assert all(event.timed for event in trip)
    assert {event.direction_id for event in trip} != {event.direction_id for event in following}
    assert trip[-1].arrival is not None
    assert following[0].arrival is not None
    assert trip[-1].arrival < following[0].arrival
    # The run was cut because its destination changed, not after a long wait.
    previous, first = recorded.cut_before("a run that changes destination")
    assert first.destination != previous.destination
    assert previous.destination != LOOP_DESTINATION
    assert first.instant - previous.instant <= OUT_OF_SERVICE


def test_a_trip_past_midnight_keeps_its_service_date_and_times_every_arrival(
    recorded: RecordedDay,
) -> None:
    trip = recorded.case_trip("a trip past midnight")

    assert all(event.timed for event in trip)
    assert chicago_date(trip[0].arrival) == RECORDED_DAY
    assert chicago_date(trip[-1].arrival) > RECORDED_DAY


def test_an_arrival_in_a_gap_in_the_pings_has_no_time_and_its_neighbours_do(
    recorded: RecordedDay,
) -> None:
    trip = recorded.case_trip("a gap in the pings")
    untimed = [index for index, event in enumerate(trip) if not event.timed]

    assert len(untimed) == 1
    gap, before, after = trip[untimed[0]], trip[untimed[0] - 1], trip[untimed[0] + 1]
    assert before.arrival is not None
    assert after.arrival is not None
    assert (after.arrival - before.arrival).total_seconds() > GAP_SECONDS
    # The train left the station between two pings far apart, not by naming another too soon.
    pings = recorded.run_pings(recorded.cases["a gap in the pings"].trip_key)
    waits = [
        (later.instant - ping.instant).total_seconds()
        for ping, later in pairwise(pings)
        if ping.platform == gap.stop_id
        and later.station != ping.station
        and before.arrival <= ping.instant <= after.arrival
    ]
    assert any(wait > GAP_SECONDS for wait in waits)


def test_a_run_moved_to_another_train_is_split_where_it_goes_back(
    recorded: RecordedDay,
) -> None:
    trip = recorded.case_trip("a run moving to another train")
    following = recorded.next_trip("a run moving to another train")
    passed = {event.stop_id for event in trip}

    # Where the run number moved, the train before the split never shows reaching its station.
    assert not trip[-1].timed
    # The new train is behind the old one, at platforms the trip had already passed.
    assert following[0].stop_id in passed
    assert following[1].stop_id in passed
    # Neither a new destination nor a long wait cut the run, so its return to a platform did.
    previous, first = recorded.cut_before("a run moving to another train")
    assert first.destination == previous.destination
    assert first.instant - previous.instant <= OUT_OF_SERVICE


def test_the_first_arrival_after_midnight_follows_a_train_of_the_night_before(
    recorded: RecordedDay,
) -> None:
    stop_id = recorded.case_stop("a headway across midnight")
    first = recorded.case_trip("a headway across midnight")[0]

    assert first.stop_id == stop_id
    assert first.arrival is not None
    assert first.headway_seconds is not None
    previous = first.arrival - timedelta(seconds=first.headway_seconds)
    assert chicago_date(first.arrival) == RECORDED_DAY
    assert chicago_date(previous) < RECORDED_DAY


def test_a_trip_with_one_platform_of_the_other_direction_takes_its_majority(
    recorded: RecordedDay,
) -> None:
    trip = recorded.case_trip("platforms that disagree")
    stop_id = recorded.case_stop("platforms that disagree")
    directions = {event.direction_id for event in trip}

    assert len(directions) == 1
    assert stop_id in {event.stop_id for event in trip}
    assert _gtfs_directions(recorded.folder, stop_id) == directions ^ {0, 1}


def _gtfs_directions(folder: Path, stop_id: str) -> set[int]:
    """The direction_ids of the recorded GTFS version's trips that stop at the platform."""
    paths = _gtfs_paths(folder)
    with duckdb.connect() as connection:
        # Paths are quoted literals and the stop a parameter, so nothing is injected.
        rows = connection.execute(
            f"SELECT DISTINCT CAST(t.direction_id AS INTEGER) "  # noqa: S608
            f"FROM read_parquet({paths['stop_times']}) st "
            f"JOIN read_parquet({paths['trips']}) t USING (trip_id) WHERE st.stop_id = ?",
            [stop_id],
        ).fetchall()
    return {row[0] for row in rows}


def _gtfs_paths(folder: Path) -> dict[str, str]:
    """The recorded GTFS version's tables, as quoted paths."""
    (version,) = (path.name for path in (folder / "gtfs" / "tables").iterdir())
    tables = ("routes", "trips", "stop_times")
    return {table: quote(str(folder / gtfs_table_key(version, table))) for table in tables}


def _row(
    recorded: RecordedDay, query: str, parameters: list[object] | None = None
) -> tuple[object, ...]:
    row = recorded.events.execute(query, parameters or []).fetchone()
    assert row is not None, f"{query} should return a row"
    return row


def test_a_recorded_rail_day_counts_its_trip_coverage_past_every_invariant(
    recorded: RecordedDay,
) -> None:
    assert recorded.inferred
    assert recorded.store.exists(trip_coverage_key(Mode.RAIL, RECORDED_DAY))


def test_recorded_rail_trip_coverage_counts_every_line_but_the_yellow_in_3_hour_blocks(
    recorded: RecordedDay,
) -> None:
    routes = _gtfs_paths(recorded.folder)["routes"]
    # The path is a quoted literal, so nothing is injected.
    rail_routes = recorded.events.execute(
        f"SELECT route_id FROM read_parquet({routes}) WHERE route_type = ?",  # noqa: S608
        [RAIL_ROUTE_TYPE],
    ).fetchall()
    counted = recorded.events.execute("SELECT DISTINCT route_id FROM coverage").fetchall()
    blocks = recorded.events.execute("SELECT DISTINCT block_start_hour FROM coverage").fetchall()

    assert {row[0] for row in counted} == {row[0] for row in rail_routes} - {YELLOW_LINE}
    assert {row[0] for row in blocks} <= set(range(0, 25, 3))


def test_each_recorded_train_trip_counts_as_seen_on_the_date_its_schedule_starts_it(
    recorded: RecordedDay,
) -> None:
    paths = _gtfs_paths(recorded.folder)
    service_dates = quote(str(recorded.folder / SERVICE_DATES_KEY))
    # Paths are quoted literals and the rest parameters, so nothing is injected.
    query = _SEEN_ON_THE_DAY.format(
        trips=paths["trips"], stop_times=paths["stop_times"], service_dates=service_dates
    )
    (expected,) = _row(
        recorded, query, [RECORDED_DAY, RECORDED_DAY - timedelta(days=1), YELLOW_LINE]
    )
    seen, unscheduled = _row(
        recorded, "SELECT sum(seen_trips), sum(unscheduled_trips) FROM coverage"
    )

    assert expected
    assert (seen, unscheduled) == (expected, 0)


def test_recorded_rail_cancellations_are_counted_only_among_trips_not_seen(
    recorded: RecordedDay,
) -> None:
    (cancelled,) = _row(recorded, "SELECT sum(cancelled_trips) FROM coverage")
    overcounted = recorded.events.execute(
        "SELECT * FROM coverage WHERE seen_trips + cancelled_trips > scheduled_trips"
    ).fetchall()

    assert cancelled
    assert overcounted == []


# A trip's date is the one whose service runs it, or the next when its first
# time is 24:00 or later, as rail dates run from midnight to midnight. A trip is
# seen with a time at 5 or more stations. The rule reads no start date, so it holds
# only because the recorded date is a Saturday. The one service it shares with the
# Friday before starts no trip in the evening. On most weekdays the evening services
# run the day before too, so a trip of that evening would wrongly count.
_SEEN_ON_THE_DAY = """
WITH firsts AS (
    SELECT trip_id,
        CAST(split_part(arg_min(arrival_time, stop_sequence), ':', 1) AS INTEGER) AS hour
    FROM read_parquet({stop_times}) GROUP BY trip_id
),
on_the_day AS (
    SELECT t.trip_id FROM read_parquet({trips}) t
    JOIN firsts f USING (trip_id)
    JOIN read_parquet({service_dates}) d ON list_contains(d.service_ids, t.service_id)
    WHERE (d.service_date = $1 AND f.hour < 24) OR (d.service_date = $2 AND f.hour >= 24)
),
seen AS (
    SELECT trip_id FROM events WHERE trip_id IS NOT NULL AND route_id <> $3
    GROUP BY trip_key, trip_id HAVING count(arrival_dt) >= 5
)
SELECT count(DISTINCT trip_id) FROM seen WHERE trip_id IN (SELECT trip_id FROM on_the_day)
"""
