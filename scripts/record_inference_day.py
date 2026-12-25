"""Record a service date's inference inputs, cut down to chosen vehicles, as a test fixture.

Reads the files inference of the mode reads for the date from the private
bucket, and writes a zip of them to stdout, each under infer/{mode}/{date}/
and its usual key, with the cases file read from stdin beside them. The data is
CTA's, so the zip belongs in the fixture folder, never in the repository.

Rail keeps every ping of the runs the cases file names, and every ping of the
lines it names within their windows, in the train files of the collection dates
before, of and after the date, so a kept run's trips are the same as in the
full file. The GTFS-Realtime vehicle positions of the date and the next keep
those of the same runs and windows, since they name each trip's GTFS trip. The
trip updates of both dates keep each update naming a rail trip of the version,
as its own trip or the trip a modification affects, since trip coverage counts
every rail trip. The GTFS tables of each version the three dates use keep every
rail route with all its trips, stop times and stops, since rail inference reads
every rail trip of the version, and compares trips with those of the dates
either side.

Bus keeps every ping of the buses the cases file names in the bus files of the
date and the next, so a kept bus's journeys are the same as in the full file.
The pattern files of both dates keep the patterns those buses ran, the vehicle
positions keep those buses' positions, and the trip updates keep the updates
of the routes they ran. The GTFS tables of the date's version, and of the next
date's when it has one, keep those routes with all their trips, stop times and
stops, since trip coverage counts every trip of a route. Every stop of a kept
pattern is kept too.

The cases file names what to keep under "keep", as in these examples. A
window's times must give their offset, such as -06:00 for Chicago in winter,
and it keeps pings from its start up to but not including its end. Everything
else in the file is for the tests.

    {"keep": {"runs": [{"line": "blue", "rn": "207"}],
              "windows": [{"line": "org", "start": "2026-11-27T23:00:00-06:00",
                           "end": "2026-11-28T01:00:00-06:00"}]}}

    {"keep": {"buses": ["8001", "1250"]}}
"""

import argparse
import io
import json
import sys
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from lamp_duck import connect, quote
from lamp_infer.rail_gtfs import RAIL_ROUTE_TYPE
from lamp_infer.settings import DEFAULT_MEMORY_LIMIT_MB
from lamp_schemas import SERVICE_DATES_KEY, Feed, Mode, compacted_key, gtfs_table_key
from lamp_storage import S3Settings, Store

# The docstring's first line, kept apart since python -OO drops docstrings.
DESCRIPTION = (
    "Record a service date's inference inputs, cut down to chosen vehicles, as a test fixture."
)
CASES_NAME = "cases.json"
GTFS_TABLES = ("routes", "trips", "stop_times", "stops")

# A zip member's name and its bytes.
Member = tuple[str, bytes]


class RecordError(Exception):
    """The fixture can't be recorded from this cases file or these stored files."""


@dataclass(frozen=True)
class Run:
    line: str
    rn: str


@dataclass(frozen=True)
class Window:
    line: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class RailKeep:
    runs: list[Run]
    windows: list[Window]


def read_rail_keep(cases_text: str) -> RailKeep:
    """Read which runs and line windows to keep from the cases file."""
    keep = _keep_object(cases_text)
    runs = [Run(_text(entry, "line"), _text(entry, "rn")) for entry in _entries(keep, "runs")]
    windows = [_window(entry) for entry in _entries(keep, "windows")]
    if not runs and not windows:
        raise RecordError('"keep" names no runs or windows, so no train would be kept')
    return RailKeep(runs, windows)


def read_bus_keep(cases_text: str) -> list[str]:
    """Read which bus numbers to keep from the cases file."""
    buses = _keep_object(cases_text).get("buses")
    if not isinstance(buses, list) or not buses:
        raise RecordError(f'"keep.buses" must be a list of bus numbers, not {buses!r}')
    for bus in buses:
        if not isinstance(bus, str) or not bus:
            raise RecordError(f"a bus number must be text that is not empty, not {bus!r}")
    return buses


def _keep_object(cases_text: str) -> dict[str, object]:
    try:
        document: object = json.loads(cases_text)
    except json.JSONDecodeError as error:
        raise RecordError(f"the cases file is not JSON: {error}") from error
    keep = document.get("keep") if isinstance(document, dict) else None
    if not isinstance(keep, dict):
        raise RecordError('the cases file must have a "keep" object')
    return keep


def _entries(keep: dict[str, object], name: str) -> list[dict[str, object]]:
    entries = keep.get(name, [])
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise RecordError(f'"keep.{name}" must be a list of objects, not {entries!r}')
    return entries


def _text(entry: dict[str, object], field: str) -> str:
    value = entry.get(field)
    if not isinstance(value, str) or not value:
        raise RecordError(f'"{field}" must be text that is not empty, not {value!r}')
    return value


def _window(entry: dict[str, object]) -> Window:
    start, end = _instant(entry, "start"), _instant(entry, "end")
    if end <= start:
        raise RecordError(f"a window must end after it starts, not {start} to {end}")
    return Window(_text(entry, "line"), start, end)


def _instant(entry: dict[str, object], field: str) -> datetime:
    text = _text(entry, field)
    try:
        instant = datetime.fromisoformat(text)
    except ValueError as error:
        raise RecordError(f'"{field}" must be an ISO time, not {text!r}') from error
    if instant.tzinfo is None:
        raise RecordError(f'"{field}" must give its offset, such as -06:00, not {text!r}')
    return instant


class Recorder:
    """Downloads stored files into a work folder and cuts them down with DuckDB."""

    def __init__(self, store: Store, connection: duckdb.DuckDBPyConnection, folder: Path) -> None:
        self._store = store
        self._connection = connection
        self._folder = folder

    def get(self, key: str) -> bytes:
        if not self._store.exists(key):
            raise RecordError(f"{key} is not in storage")
        return self._store.get(key)

    def source(self, key: str) -> str:
        """A quoted path to a downloaded copy of the stored file, for read_parquet."""
        path = self._folder / key.replace("/", "-")
        path.write_bytes(self.get(key))
        return quote(str(path))

    def hold(self, table: str, columns: str, rows: Sequence[Sequence[object]]) -> None:
        """A temporary table of the rows, for the cut queries to read."""
        self._connection.execute(f"CREATE TEMP TABLE {table} ({columns})")
        if rows:
            marks = ", ".join("?" for _ in rows[0])
            # The table name is a constant, and values are parameters.
            self._connection.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)  # noqa: S608

    def execute(self, statement: str) -> None:
        self._connection.execute(statement)

    def column(self, query: str) -> list[object]:
        """The first column of the query's rows."""
        return [row[0] for row in self._connection.execute(query).fetchall()]

    def mapped_version(self, day: date) -> str | None:
        """The GTFS version the service date map gives the date, if it gives one."""
        source = self.source(SERVICE_DATES_KEY)
        # The source is a quoted literal, and the date a parameter, so nothing is injected.
        row = self._connection.execute(
            f"SELECT static_version FROM read_parquet({source}) WHERE service_date = ?",  # noqa: S608
            [day],
        ).fetchone()
        return None if row is None else str(row[0])

    def static_version(self, day: date) -> str:
        """The GTFS version the service date map gives the date, which it must give."""
        version = self.mapped_version(day)
        if version is None:
            raise RecordError(f"{SERVICE_DATES_KEY} maps no GTFS version to {day}")
        return version

    def copy(self, query: str) -> bytes:
        """The query's rows as a Parquet file, with the columns and types it gives."""
        path = self._folder / "cut.parquet"
        self._connection.execute(f"COPY ({query}) TO {quote(str(path))} (FORMAT parquet)")
        data = path.read_bytes()
        path.unlink()
        return data


Recording = Callable[[Recorder, date], list[Member]]


def record(store: Store, mode: Mode, day: date, cases_text: str) -> list[Member]:
    """Every file of the fixture, named as it goes in the zip."""
    recording = _recording(mode, cases_text)
    # DuckDB spills to a folder of the run's own, as inference does, since the
    # folder the script runs in may not be writable, and holds to inference's
    # memory limit, so a run fits beside the collector.
    with (
        TemporaryDirectory() as work,
        connect(Path(work) / "spill", DEFAULT_MEMORY_LIMIT_MB) as connection,
    ):
        recorder = Recorder(store, connection, Path(work))
        members = [(SERVICE_DATES_KEY, recorder.get(SERVICE_DATES_KEY))]
        members += recording(recorder, day)
    members.append((CASES_NAME, cases_text.encode()))
    return [(f"infer/{mode.value}/{day.isoformat()}/{name}", data) for name, data in members]


def _recording(mode: Mode, cases_text: str) -> Recording:
    """The mode's recording, with what to keep read before anything is downloaded."""
    if mode is Mode.BUS:
        return partial(record_bus, buses=read_bus_keep(cases_text))
    return partial(record_rail, keep=read_rail_keep(cases_text))


def cut_files(recorder: Recorder, feed: Feed, dates: Sequence[date], query: str) -> list[Member]:
    """Each date's compacted file of the feed, cut by the query over its source."""
    members: list[Member] = []
    for collection_date in dates:
        key = compacted_key(feed, collection_date)
        members.append((key, recorder.copy(query.format(source=recorder.source(key)))))
    return members


def _following(day: date) -> tuple[date, date]:
    return day, day + timedelta(days=1)


def record_rail(recorder: Recorder, day: date, keep: RailKeep) -> list[Member]:
    """The rail files of the fixture, cut to the kept runs and windows."""
    runs = [[run.line, run.rn] for run in keep.runs]
    recorder.hold("keep_runs", "line VARCHAR, rn VARCHAR", runs)
    windows = [[window.line, window.start, window.end] for window in keep.windows]
    recorder.hold(
        "keep_windows", "line VARCHAR, window_start TIMESTAMPTZ, window_end TIMESTAMPTZ", windows
    )
    version = recorder.static_version(day)
    routes, trips = (
        recorder.source(gtfs_table_key(version, table)) for table in ("routes", "trips")
    )
    recorder.execute(_HOLD_RAIL_TRIPS.format(routes=routes, trips=trips))
    train_dates = (day - timedelta(days=1), *_following(day))
    members = cut_files(recorder, Feed.TRAIN_POSITIONS, train_dates, _KEPT_TRAINS)
    members += cut_files(
        recorder, Feed.GTFSRT_VEHICLE_POSITIONS, _following(day), _KEPT_TRAIN_POSITIONS
    )
    members += cut_files(recorder, Feed.GTFSRT_TRIP_UPDATES, _following(day), _RAIL_TRIP_UPDATES)
    for each_version in versions_of(recorder, day, train_dates):
        members += gtfs_members(recorder, each_version, _RAIL_TABLES)
    return members


def record_bus(recorder: Recorder, day: date, buses: list[str]) -> list[Member]:
    """The bus files of the fixture, cut to the kept buses and the routes they ran."""
    recorder.hold("keep_buses", "vid VARCHAR", [[bus] for bus in buses])
    members = bus_ping_members(recorder, day)
    members += pattern_members(recorder, day)
    members += cut_files(recorder, Feed.GTFSRT_VEHICLE_POSITIONS, _following(day), _BUS_POSITIONS)
    members += cut_files(recorder, Feed.GTFSRT_TRIP_UPDATES, _following(day), _ROUTE_UPDATES)
    for version in versions_of(recorder, day, _following(day)):
        members += gtfs_members(recorder, version, _BUS_TABLES)
    return members


def versions_of(recorder: Recorder, day: date, dates: Sequence[date]) -> list[str]:
    """The date's GTFS version, which it must have, then any others the dates use, each once."""
    versions = [recorder.static_version(day)]
    for each in dates:
        version = recorder.mapped_version(each)
        if version is not None and version not in versions:
            versions.append(version)
    return versions


def bus_ping_members(recorder: Recorder, day: date) -> list[Member]:
    """The bus files of the date and the next, cut to the kept buses.

    Every pattern and route the kept buses ran is held for the cuts after.
    """
    recorder.hold("kept_runs", "vid VARCHAR, pid INTEGER, rt VARCHAR", [])
    members: list[Member] = []
    for collection_date in _following(day):
        key = compacted_key(Feed.BUS_VEHICLES, collection_date)
        source = recorder.source(key)
        recorder.execute(_HOLD_KEPT_RUNS.format(source=source))
        members.append((key, recorder.copy(_KEPT_BUSES.format(source=source))))
    _refuse_missing(recorder, _BUSES_WITHOUT_PINGS, "the bus files have no pings of buses")
    return members


def pattern_members(recorder: Recorder, day: date) -> list[Member]:
    """The pattern files of the date and the next, cut to the patterns the kept buses ran.

    Every stop of those patterns is held for the GTFS cut.
    """
    recorder.hold("kept_patterns", "pid INTEGER, stpid VARCHAR", [])
    members: list[Member] = []
    for collection_date in _following(day):
        key = compacted_key(Feed.BUS_PATTERNS, collection_date)
        source = recorder.source(key)
        recorder.execute(_HOLD_KEPT_PATTERNS.format(source=source))
        members.append((key, recorder.copy(_KEPT_PATTERN_POINTS.format(source=source))))
    _refuse_missing(recorder, _PATTERNS_WITHOUT_POINTS, "the pattern files have no patterns")
    return members


def _refuse_missing(recorder: Recorder, query: str, message: str) -> None:
    missing = recorder.column(query)
    if missing:
        raise RecordError(f"{message} {', '.join(str(value) for value in missing)}")


def gtfs_members(recorder: Recorder, version: str, queries: dict[str, str]) -> list[Member]:
    """The version's GTFS tables, each cut by its query."""
    sources = {table: recorder.source(gtfs_table_key(version, table)) for table in GTFS_TABLES}
    kept_stop_times = queries["stop_times"].format(**sources)
    kept_stops = f"SELECT stop_id FROM ({kept_stop_times})"  # noqa: S608
    return [
        (
            gtfs_table_key(version, table),
            recorder.copy(queries[table].format(**sources, kept_stops=kept_stops)),
        )
        for table in GTFS_TABLES
    ]


# Every query below is built from constants, and each source is a quoted
# literal, so nothing is injected.

_KEPT_TRAINS = """
SELECT t.* FROM read_parquet({source}) t
WHERE EXISTS (SELECT 1 FROM keep_runs k WHERE k.line = t.line AND k.rn = t.rn)
    OR EXISTS (
        SELECT 1 FROM keep_windows w
        WHERE w.line = t.line AND t.prdt_utc >= w.window_start AND t.prdt_utc < w.window_end
    )
"""

# A train's position names its run as vehicle_id and its line as trip_route_id,
# which GTFS-Realtime writes in another case than Train Tracker.
_KEPT_TRAIN_POSITIONS = """
SELECT p.* FROM read_parquet({source}) p
WHERE EXISTS (
        SELECT 1 FROM keep_runs k
        WHERE lower(k.line) = lower(p.trip_route_id) AND k.rn = p.vehicle_id
    )
    OR EXISTS (
        SELECT 1 FROM keep_windows w
        WHERE lower(w.line) = lower(p.trip_route_id)
            AND p.timestamp_utc >= w.window_start AND p.timestamp_utc < w.window_end
    )
"""

_KEPT_BUSES = "SELECT * FROM read_parquet({source}) WHERE vid IN (SELECT vid FROM keep_buses)"

_HOLD_KEPT_RUNS = (
    "INSERT INTO kept_runs SELECT DISTINCT vid, pid, rt FROM read_parquet({source}) "
    "WHERE vid IN (SELECT vid FROM keep_buses)"
)

_BUSES_WITHOUT_PINGS = (
    "SELECT vid FROM keep_buses WHERE vid NOT IN (SELECT vid FROM kept_runs) ORDER BY vid"
)

_HOLD_KEPT_PATTERNS = (
    "INSERT INTO kept_patterns SELECT DISTINCT pid, stpid FROM read_parquet({source}) "
    "WHERE pid IN (SELECT pid FROM kept_runs)"
)

_KEPT_PATTERN_POINTS = (
    "SELECT * FROM read_parquet({source}) WHERE pid IN (SELECT pid FROM kept_runs)"
)

_PATTERNS_WITHOUT_POINTS = (
    "SELECT DISTINCT pid FROM kept_runs WHERE pid IS NOT NULL "
    "AND pid NOT IN (SELECT pid FROM kept_patterns) ORDER BY pid"
)

_BUS_POSITIONS = (
    "SELECT * FROM read_parquet({source}) WHERE vehicle_id IN (SELECT vid FROM keep_buses)"
)

_ROUTE_UPDATES = (
    "SELECT * FROM read_parquet({source}) WHERE trip_route_id IN (SELECT rt FROM kept_runs)"
)

_RAIL_ROUTES = (
    "SELECT route_id FROM read_parquet({routes}) "  # noqa: S608
    f"WHERE route_type = '{RAIL_ROUTE_TYPE}'"
)

_HOLD_RAIL_TRIPS = (
    "CREATE TEMP TABLE rail_trips AS SELECT trip_id FROM read_parquet({trips}) "  # noqa: S608
    f"WHERE route_id IN ({_RAIL_ROUTES})"
)

# Trip coverage reads a mark by the trip it names, so updates are kept by trip
# rather than route.
_RAIL_TRIP_UPDATES = (
    "SELECT * FROM read_parquet({source}) "
    "WHERE trip_trip_id IN (SELECT trip_id FROM rail_trips) "
    "OR trip_modified_trip_affected_trip_id IN (SELECT trip_id FROM rail_trips)"
)

# Each table's rail rows. A stop is kept when a rail trip stops at it or it is
# the parent station of one that is.
_RAIL_TABLES = {
    "routes": (
        "SELECT * FROM read_parquet({routes}) "  # noqa: S608
        f"WHERE route_type = '{RAIL_ROUTE_TYPE}'"
    ),
    "trips": (
        "SELECT * FROM read_parquet({trips}) "  # noqa: S608
        f"WHERE route_id IN ({_RAIL_ROUTES})"
    ),
    "stop_times": (
        "SELECT * FROM read_parquet({stop_times}) "  # noqa: S608
        "WHERE trip_id IN (SELECT trip_id FROM read_parquet({trips}) "
        f"WHERE route_id IN ({_RAIL_ROUTES}))"
    ),
    "stops": (
        "SELECT * FROM read_parquet({stops}) WHERE stop_id IN ({kept_stops}) "
        "OR stop_id IN (SELECT parent_station FROM read_parquet({stops}) "
        "WHERE stop_id IN ({kept_stops}))"
    ),
}

_BUS_ROUTES = "SELECT rt FROM kept_runs"

# Each table's rows for the routes the kept buses ran. A stop is kept when a
# trip of those routes stops at it or a kept pattern has it.
_BUS_TABLES = {
    "routes": f"SELECT * FROM read_parquet({{routes}}) WHERE route_id IN ({_BUS_ROUTES})",  # noqa: S608
    "trips": f"SELECT * FROM read_parquet({{trips}}) WHERE route_id IN ({_BUS_ROUTES})",  # noqa: S608
    "stop_times": (
        "SELECT * FROM read_parquet({stop_times}) "  # noqa: S608
        "WHERE trip_id IN (SELECT trip_id FROM read_parquet({trips}) "
        f"WHERE route_id IN ({_BUS_ROUTES}))"
    ),
    "stops": (
        "SELECT * FROM read_parquet({stops}) WHERE stop_id IN ({kept_stops}) "
        "OR stop_id IN (SELECT stpid FROM kept_patterns)"
    ),
}


def zip_bytes(members: Sequence[Member]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in members:
            archive.writestr(name, data)
    return buffer.getvalue()


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("mode", type=Mode, choices=list(Mode), help="bus or rail")
    parser.add_argument("day", type=date.fromisoformat, help="service date, as YYYY-MM-DD")
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    arguments = parse_arguments(argv)
    if sys.stdout.isatty():
        sys.stderr.write("the zip goes to stdout, so send it to a file, as in > fixture.zip\n")
        return 2
    store = S3Settings().private_store()
    try:
        members = record(store, arguments.mode, arguments.day, sys.stdin.read())
    except RecordError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.buffer.write(zip_bytes(members))
    for name, data in members:
        sys.stderr.write(f"{name}: {len(data)} bytes\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
