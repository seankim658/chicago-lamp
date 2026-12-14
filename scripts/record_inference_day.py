"""Record a service date's rail inference inputs, cut down to chosen trains, as a test fixture.

Reads the files rail inference reads for the date from the private bucket, and
writes a zip of them to stdout, each under infer/{date}/ and its usual key,
with the cases file read from stdin beside them. The train files of the
collection dates before, of and after the date keep every ping of the runs the
cases file names, and every ping of the lines it names within their windows,
so a kept run's trips are the same as in the full file. The GTFS-Realtime
vehicle positions of the date and the next keep those of the same runs and
windows, since they name each trip's GTFS trip. The GTFS tables keep
every rail route with all its trips, stop times and stops, since rail
inference reads every rail trip of the version. The data is CTA's, so the zip
belongs in the fixture folder, never in the repository.

The cases file names what to keep under "keep", as in this example. A window's
times must give their offset, such as -06:00 for Chicago in winter, and it
keeps pings from its start up to but not including its end. Everything else in
the file is for the tests.

    {"keep": {"runs": [{"line": "blue", "rn": "207"}],
              "windows": [{"line": "org", "start": "2026-11-27T23:00:00-06:00",
                           "end": "2026-11-28T01:00:00-06:00"}]}}
"""

import argparse
import io
import json
import sys
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from lamp_duck import quote
from lamp_infer.rail_gtfs import RAIL_ROUTE_TYPE
from lamp_schemas import SERVICE_DATES_KEY, Feed, compacted_key, gtfs_table_key
from lamp_storage import S3Settings, Store

# The docstring's first line, kept apart since python -OO drops docstrings.
DESCRIPTION = (
    "Record a service date's rail inference inputs, cut down to chosen trains, as a test fixture."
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
class Keep:
    runs: list[Run]
    windows: list[Window]


def read_keep(cases_text: str) -> Keep:
    """Read which runs and line windows to keep from the cases file."""
    try:
        document: object = json.loads(cases_text)
    except json.JSONDecodeError as error:
        raise RecordError(f"the cases file is not JSON: {error}") from error
    keep = document.get("keep") if isinstance(document, dict) else None
    if not isinstance(keep, dict):
        raise RecordError('the cases file must have a "keep" object')
    runs = [Run(_text(entry, "line"), _text(entry, "rn")) for entry in _entries(keep, "runs")]
    windows = [_window(entry) for entry in _entries(keep, "windows")]
    if not runs and not windows:
        raise RecordError('"keep" names no runs or windows, so no train would be kept')
    return Keep(runs, windows)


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

    def load_keep(self, keep: Keep) -> None:
        """Hold the kept runs and windows as tables the train cut reads."""
        self._connection.execute("CREATE TEMP TABLE keep_runs (line VARCHAR, rn VARCHAR)")
        self._connection.executemany(
            "INSERT INTO keep_runs VALUES (?, ?)", [[run.line, run.rn] for run in keep.runs]
        )
        self._connection.execute(
            "CREATE TEMP TABLE keep_windows "
            "(line VARCHAR, window_start TIMESTAMPTZ, window_end TIMESTAMPTZ)"
        )
        self._connection.executemany(
            "INSERT INTO keep_windows VALUES (?, ?, ?)",
            [[window.line, window.start, window.end] for window in keep.windows],
        )

    def static_version(self, day: date) -> str:
        """The GTFS version the service date map gives the date."""
        source = self.source(SERVICE_DATES_KEY)
        # The source is a quoted literal, and the date a parameter, so nothing is injected.
        row = self._connection.execute(
            f"SELECT static_version FROM read_parquet({source}) WHERE service_date = ?",  # noqa: S608
            [day],
        ).fetchone()
        if row is None:
            raise RecordError(f"{SERVICE_DATES_KEY} maps no GTFS version to {day}")
        version: str = row[0]
        return version

    def copy(self, query: str) -> bytes:
        """The query's rows as a Parquet file, with the columns and types it gives."""
        path = self._folder / "cut.parquet"
        self._connection.execute(f"COPY ({query}) TO {quote(str(path))} (FORMAT parquet)")
        data = path.read_bytes()
        path.unlink()
        return data


def record(store: Store, day: date, cases_text: str) -> list[Member]:
    """Every file of the fixture, named as it goes in the zip."""
    keep = read_keep(cases_text)
    with TemporaryDirectory() as work, duckdb.connect() as connection:
        connection.execute("SET TimeZone = 'UTC'")
        recorder = Recorder(store, connection, Path(work))
        recorder.load_keep(keep)
        version = recorder.static_version(day)
        members = [(SERVICE_DATES_KEY, recorder.get(SERVICE_DATES_KEY))]
        members += train_members(recorder, day)
        members += position_members(recorder, day)
        members += gtfs_members(recorder, version)
    members.append((CASES_NAME, cases_text.encode()))
    return [(f"infer/{day.isoformat()}/{name}", data) for name, data in members]


def train_members(recorder: Recorder, day: date) -> list[Member]:
    """The train files of the collection dates rail inference reads, cut to the kept trains."""
    members: list[Member] = []
    for offset in (-1, 0, 1):
        key = compacted_key(Feed.TRAIN_POSITIONS, day + timedelta(days=offset))
        query = _KEPT_TRAINS.format(source=recorder.source(key))
        members.append((key, recorder.copy(query)))
    return members


def position_members(recorder: Recorder, day: date) -> list[Member]:
    """The vehicle position files rail inference reads, cut to the kept trains."""
    members: list[Member] = []
    for offset in (0, 1):
        key = compacted_key(Feed.GTFSRT_VEHICLE_POSITIONS, day + timedelta(days=offset))
        query = _KEPT_POSITIONS.format(source=recorder.source(key))
        members.append((key, recorder.copy(query)))
    return members


def gtfs_members(recorder: Recorder, version: str) -> list[Member]:
    """The GTFS tables rail inference reads, cut to rail routes and what they use."""
    sources = {table: recorder.source(gtfs_table_key(version, table)) for table in GTFS_TABLES}
    rail_stop_times = _RAIL_TABLES["stop_times"].format(**sources)
    rail_stops = f"SELECT stop_id FROM ({rail_stop_times})"  # noqa: S608
    queries = {
        table: query.format(**sources, rail_stops=rail_stops)
        for table, query in _RAIL_TABLES.items()
    }
    return [
        (gtfs_table_key(version, table), recorder.copy(queries[table])) for table in GTFS_TABLES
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
_KEPT_POSITIONS = """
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

_RAIL_ROUTES = (
    "SELECT route_id FROM read_parquet({routes}) "  # noqa: S608
    f"WHERE route_type = '{RAIL_ROUTE_TYPE}'"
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
        "SELECT * FROM read_parquet({stops}) WHERE stop_id IN ({rail_stops}) "
        "OR stop_id IN (SELECT parent_station FROM read_parquet({stops}) "
        "WHERE stop_id IN ({rail_stops}))"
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
    parser.add_argument("day", type=date.fromisoformat, help="service date, as YYYY-MM-DD")
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    arguments = parse_arguments(argv)
    if sys.stdout.isatty():
        sys.stderr.write("the zip goes to stdout, so send it to a file, as in > fixture.zip\n")
        return 2
    try:
        members = record(S3Settings().private_store(), arguments.day, sys.stdin.read())
    except RecordError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.buffer.write(zip_bytes(members))
    for name, data in members:
        sys.stderr.write(f"{name}: {len(data)} bytes\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
