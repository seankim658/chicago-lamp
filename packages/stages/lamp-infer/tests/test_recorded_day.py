"""Inference on a recorded service date, cut down to one real bus for each hard case.

The recording is CTA data, so it stays outside the repository, under
infer/bus/2026-12-12 in the fixture folder, and these tests skip when it is
absent. It holds every file bus inference reads, under its usual key, cut down
by scripts/record_inference_day.py, and a cases.json that names the bus and
trip picked for each case. A case whose events can't say why it is what it is,
such as a stop with no time, is checked against the recorded bus pings as well.
"""

import json
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import pytest
from lamp_duck import quote
from lamp_infer.bus_day import BusGathering, GatheredBusDay
from lamp_infer.bus_events import BusEventOutput
from lamp_infer.bus_trip_coverage import BusTripCoverageOutput
from lamp_infer.day import DayInference, ModeWork, Output, Workspace
from lamp_schemas import Feed, Mode, compacted_key, event_key, trip_coverage_key
from lamp_storage import LocalStore

RECORDED_DAY = date(2026, 12, 12)
CASES_FILE = "cases.json"
CHICAGO = ZoneInfo("America/Chicago")
# A stop between two pings further apart than this has no time.
GAP_SECONDS = 120


@dataclass(frozen=True)
class Case:
    vid: str
    tatripid: str


@dataclass(frozen=True)
class Stop:
    sequence: int
    arrival: datetime | None
    departure: datetime | None
    detoured: bool
    pattern: str

    @property
    def timed(self) -> bool:
        return self.arrival is not None


@dataclass(frozen=True)
class Ping:
    instant: datetime


@dataclass(frozen=True)
class RecordedDay:
    inferred: bool
    store: LocalStore
    events: duckdb.DuckDBPyConnection
    cases: dict[str, Case]

    def trip(self, case_name: str) -> list[Stop]:
        """Return the stops of the case's trip in order, from its one trip_key."""
        case = self.cases[case_name]
        keys = self.events.execute(_TRIP_KEYS, [case.vid, case.tatripid]).fetchall()
        assert len(keys) == 1, f"{case_name} should be one trip, not {keys}"
        rows = self.events.execute(_TRIP_STOPS, [keys[0][0]]).fetchall()
        return [Stop(*row) for row in rows]

    def bus_pings(self, case_name: str) -> list[Ping]:
        """Every ping of the case's bus in the recorded bus files, in time order."""
        rows = self.events.execute(_BUS_PINGS, [self.cases[case_name].vid]).fetchall()
        return [Ping(*row) for row in rows]

    def trip_ping_dates(self, case_name: str) -> set[tuple[date, str | None]]:
        """The Chicago dates of the case's bus's pings under its tatripid, with each one's stsd."""
        case = self.cases[case_name]
        rows = self.events.execute(_TRIP_PINGS, [case.vid, case.tatripid]).fetchall()
        return {(instant.astimezone(CHICAGO).date(), stsd) for instant, stsd in rows}

    def pinged_patterns(self, case_name: str) -> set[str]:
        """The patterns the case's bus reported under the case's tatripid."""
        case = self.cases[case_name]
        rows = self.events.execute(_PINGED_PATTERNS, [case.vid, case.tatripid]).fetchall()
        return {str(pid) for (pid,) in rows}

    def detour_patterns(self) -> set[str]:
        """The patterns with a detour ID in the recorded pattern files."""
        rows = self.events.execute(_DETOUR_PATTERNS).fetchall()
        return {str(pid) for (pid,) in rows}


_TRIP_KEYS = (
    "SELECT DISTINCT trip_key FROM events "
    "WHERE vehicle_label = ? AND split_part(trip_key, ':', 2) = ?"
)
# Each ping once, as its first poll saw it, since a ping polled on both sides
# of midnight is in two collection dates' files.
_BUS_PINGS = (
    "SELECT tmstmp_utc FROM pings WHERE vid = ? AND tmstmp_utc IS NOT NULL "
    "QUALIFY row_number() OVER (PARTITION BY tmstmp_utc ORDER BY poll_time_utc) = 1 "
    "ORDER BY tmstmp_utc"
)
_TRIP_PINGS = (
    "SELECT tmstmp_utc, stsd FROM pings WHERE vid = ? AND tatripid = ? AND tmstmp_utc IS NOT NULL"
)
_PINGED_PATTERNS = (
    "SELECT DISTINCT pid FROM pings WHERE vid = ? AND tatripid = ? AND pid IS NOT NULL"
)
_DETOUR_PATTERNS = "SELECT DISTINCT pid FROM patterns WHERE dtrid IS NOT NULL"
_TRIP_STOPS = (
    "SELECT stop_sequence, arrival_dt, departure_dt, detoured, pattern_id FROM events "
    "WHERE trip_key = ? ORDER BY stop_sequence"
)


@pytest.fixture(scope="module")
def recorded(cta_fixtures: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[RecordedDay]:
    """Infer the recorded date into a copy of its store, once for every test here."""
    folder = cta_fixtures / "infer" / "bus" / RECORDED_DAY.isoformat()
    if not folder.is_dir():
        pytest.skip(
            f"no recorded service date, unpack it into infer/bus/{RECORDED_DAY} of the fixtures"
        )
    root = tmp_path_factory.mktemp("recorded")
    shutil.copytree(folder, root / "store", ignore=shutil.ignore_patterns(CASES_FILE))
    (root / "work").mkdir()
    store = LocalStore(root / "store")
    outputs: list[Output[GatheredBusDay]] = [
        BusEventOutput(store, "0.0.0"),
        BusTripCoverageOutput(store, "0.0.0"),
    ]
    bus = ModeWork(BusGathering(store), outputs)
    inferred = DayInference(Workspace(root / "work"), [bus]).infer(RECORDED_DAY)
    connection = duckdb.connect()
    connection.execute("SET TimeZone = 'UTC'")
    dates = (RECORDED_DAY, RECORDED_DAY + timedelta(days=1))
    buses = ", ".join(
        quote(str(root / "store" / compacted_key(Feed.BUS_VEHICLES, each))) for each in dates
    )
    # The paths are quoted literals, so nothing is injected.
    connection.execute(f"CREATE TABLE pings AS SELECT * FROM read_parquet([{buses}])")  # noqa: S608
    patterns = ", ".join(
        quote(str(root / "store" / compacted_key(Feed.BUS_PATTERNS, each))) for each in dates
    )
    connection.execute(
        f"CREATE TABLE patterns AS SELECT * FROM read_parquet([{patterns}])"  # noqa: S608
    )
    if inferred:
        events = root / "store" / event_key(Mode.BUS, RECORDED_DAY)
        # The path is a quoted literal, so nothing is injected.
        source = f"read_parquet({quote(str(events))})"
        connection.execute(f"CREATE TABLE events AS SELECT * FROM {source}")  # noqa: S608
    yield RecordedDay(inferred, store, connection, _read_cases(folder / CASES_FILE))
    connection.close()


def _read_cases(path: Path) -> dict[str, Case]:
    cases = json.loads(path.read_text())["cases"]
    return {case["name"]: Case(case["vid"], case["tatripid"]) for case in cases}


def untimed_run(stops: list[Stop]) -> list[int]:
    """Return the stop sequences without times, asserting they are one unbroken run."""
    untimed = [stop.sequence for stop in stops if not stop.timed]
    assert untimed, "the trip should have stops without times"
    assert untimed == list(range(untimed[0], untimed[-1] + 1)), f"not one run: {untimed}"
    return untimed


def test_a_recorded_day_infers_its_events_and_coverage_past_every_invariant(
    recorded: RecordedDay,
) -> None:
    assert recorded.inferred
    assert recorded.store.exists(event_key(Mode.BUS, RECORDED_DAY))
    assert recorded.store.exists(trip_coverage_key(Mode.BUS, RECORDED_DAY))


def test_every_recorded_event_has_a_gtfs_route_and_direction(recorded: RecordedDay) -> None:
    missing = recorded.events.execute(
        "SELECT count(*) FROM events WHERE route_id IS NULL OR direction_id IS NULL"
    ).fetchall()

    assert missing == [(0,)]


def test_a_trip_on_a_detour_pattern_is_detoured_and_the_same_bus_off_it_is_not(
    recorded: RecordedDay,
) -> None:
    case = recorded.cases["a detour"]
    patterns = recorded.events.execute(
        "SELECT pattern_id, bool_and(detoured), bool_or(detoured) FROM events "
        "WHERE vehicle_label = ? GROUP BY pattern_id ORDER BY pattern_id",
        [case.vid],
    ).fetchall()

    assert all(stop.detoured for stop in recorded.trip("a detour"))
    assert {all_detoured for _, all_detoured, _ in patterns} == {True, False}
    assert all(all_detoured == any_detoured for _, all_detoured, any_detoured in patterns)
    # The pattern files mark detours apart from inference, and the bus reported
    # the trip's pattern itself.
    detours = recorded.detour_patterns()
    detoured = {pattern for pattern, all_detoured, _ in patterns if all_detoured}
    undetoured = {pattern for pattern, all_detoured, _ in patterns if not all_detoured}
    trip_patterns = {stop.pattern for stop in recorded.trip("a detour")}
    assert trip_patterns <= recorded.pinged_patterns("a detour")
    assert detoured <= detours
    assert not undetoured & detours


def test_stops_in_a_gap_in_the_pings_have_no_times_and_the_gap_is_over_two_minutes(
    recorded: RecordedDay,
) -> None:
    stops = recorded.trip("a gap in the pings")
    by_sequence = {stop.sequence: stop for stop in stops}
    untimed = untimed_run(stops)
    before = by_sequence[untimed[0] - 1]
    after = by_sequence[untimed[-1] + 1]

    assert before.departure is not None
    assert after.arrival is not None
    assert (after.arrival - before.departure).total_seconds() > GAP_SECONDS
    # The bus went quiet across the stops, rather than jumping between pings that kept coming.
    pings = recorded.bus_pings("a gap in the pings")
    waits = [
        (later.instant - ping.instant).total_seconds()
        for ping, later in pairwise(pings)
        if ping.instant < after.arrival and later.instant > before.departure
    ]
    assert any(wait > GAP_SECONDS for wait in waits)


def test_a_trip_past_midnight_keeps_its_service_date_and_times_every_stop(
    recorded: RecordedDay,
) -> None:
    stops = recorded.trip("a trip past midnight")
    first, last = stops[0], stops[-1]

    assert all(stop.timed for stop in stops)
    assert first.arrival is not None
    assert last.departure is not None
    assert first.arrival.astimezone(CHICAGO).date() == RECORDED_DAY
    assert last.departure.astimezone(CHICAGO).date() > RECORDED_DAY
    # Bus Tracker itself kept the date as the trip's service date after midnight.
    ping_dates = recorded.trip_ping_dates("a trip past midnight")
    assert {stsd for _, stsd in ping_dates} == {RECORDED_DAY.isoformat()}
    assert any(day == RECORDED_DAY for day, _ in ping_dates)
    assert any(day > RECORDED_DAY for day, _ in ping_dates)


def test_a_bus_that_joins_its_route_partway_has_no_times_at_the_stops_it_skipped(
    recorded: RecordedDay,
) -> None:
    # The bus reports its pattern's start while it drives there, so its first
    # stop has no time either.
    stops = recorded.trip("a bus off its route")
    untimed = untimed_run(stops)
    joined = untimed[-1] + 1

    assert untimed[0] == stops[0].sequence
    assert all(stop.timed for stop in stops if stop.sequence >= joined)
