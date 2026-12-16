"""Pick the trips a recorded service date's tests check, and write its cases file.

Reads the date's events of the mode from the private bucket, finds the trips
that fit each case the recorded-day tests check, and writes to stdout the
cases file that scripts/record_inference_day.py reads. Each case's candidates
are listed on stderr, numbered, with what makes each fit, and the first is
picked unless --pick names another.

A rail case is checked against the train pings of the collection dates before,
of and after the date, as well as the events, since an event without a time
doesn't say why it has none. A gap in the pings must have two pings more than
120 seconds apart around its arrival, not a flicker. A run moving to another
train must have been cut where neither its destination changed nor 30 minutes
passed, which leaves only a run seen going back to a platform it left. A run
that changes destination must have been cut where its destination changed,
from anywhere but the Loop.

A bus case is checked against the bus pings of the collection dates of and
after the date as well. A gap in the pings must have two of the bus's pings in
a row more than 120 seconds apart within its stops without times, since a jump
in the reported position, or pings dropped for falling back along the pattern,
leave stops untimed between pings that came every 30 seconds. A detour must
have been reported by the bus on a pattern with a detour ID in the pattern
files, and the same bus's undetoured trips on patterns without one. A trip
past midnight must have pings under its tatripid on both sides of midnight,
each with the date as its stsd. A bus off its
route must have stops without times from its first, and pings before it joins
that report the pattern's start from well away from it, since a gap in the
pings at the start of a trip leaves the same stops untimed.

    find_fixture_cases.py rail 2026-12-12 > cases.json
    find_fixture_cases.py rail 2026-12-12 --pick "a gap in the pings=2" > cases.json
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TextIO
from zoneinfo import ZoneInfo

import duckdb
from lamp_duck import connect, quote
from lamp_infer.settings import DEFAULT_MEMORY_LIMIT_MB
from lamp_schemas import SERVICE_DATES_KEY, Feed, Mode, compacted_key, event_key, gtfs_table_key
from lamp_storage import S3Settings, Store

# The docstring's first line, kept apart since python -OO drops docstrings.
DESCRIPTION = "Pick the trips a recorded service date's tests check, and write its cases file."
CHICAGO = ZoneInfo("America/Chicago")
# How many of a case's candidates are listed.
LISTED = 5
# How far a headway's window reaches past each of its two arrivals, so both
# trains' arrivals are inferred from pings either side.
WINDOW_MARGIN = timedelta(minutes=30)
# Columns a case query gives that are not fields of the case.
NOTE = "note"
WINDOW_START = "window_start"
WINDOW_END = "window_end"
_NOT_FIELDS = (NOTE, WINDOW_START, WINDOW_END)
# A ping reporting the pattern's start from this far away is plainly off its
# route, well past where inference stops counting a ping at a stop.
OFF_ROUTE_FEET = 1000
# The earth's mean radius, 6,371 km.
EARTH_RADIUS_FEET = 20_902_231
# Pings further apart than this can't time a stop between them.
GAP_SECONDS = 120


class CaseError(Exception):
    """A case can't be picked from the stored files or the picks asked for."""


@dataclass(frozen=True)
class Candidate:
    """A trip that fits a case, with the case's fields and what makes it fit."""

    fields: dict[str, str]
    note: str
    window: tuple[datetime, datetime] | None


@dataclass(frozen=True)
class Picked:
    name: str
    candidate: Candidate


class Finder:
    """Downloads stored files into a work folder and asks DuckDB for each case's candidates."""

    def __init__(self, store: Store, connection: duckdb.DuckDBPyConnection, folder: Path) -> None:
        self._store = store
        self._connection = connection
        self._folder = folder

    def source(self, key: str) -> str:
        """A quoted path to a downloaded copy of the stored file, for read_parquet."""
        if not self._store.exists(key):
            raise CaseError(f"{key} is not in storage")
        path = self._folder / key.replace("/", "-")
        path.write_bytes(self._store.get(key))
        return quote(str(path))

    def execute(self, statement: str) -> None:
        self._connection.execute(statement)

    def static_version(self, day: date) -> str:
        source = self.source(SERVICE_DATES_KEY)
        # The source is a quoted literal, and the date a parameter, so nothing is injected.
        row = self._connection.execute(
            f"SELECT static_version FROM read_parquet({source}) WHERE service_date = ?",  # noqa: S608
            [day],
        ).fetchone()
        if row is None:
            raise CaseError(f"{SERVICE_DATES_KEY} maps no GTFS version to {day}")
        return str(row[0])

    def candidates(self, name: str, query: str, day: date) -> list[Candidate]:
        """The trips that fit the case, best first, failing when none does."""
        cursor = self._connection.execute(query)
        names = [column[0] for column in cursor.description]
        found = [_candidate(dict(zip(names, row, strict=True))) for row in cursor.fetchall()]
        if not found:
            raise CaseError(f"no trip on {day} fits {name!r}")
        return found


def _candidate(row: dict[str, object]) -> Candidate:
    fields = {
        key: str(value)
        for key, value in row.items()
        if key not in _NOT_FIELDS and value is not None
    }
    start, end = row.get(WINDOW_START), row.get(WINDOW_END)
    window = (start, end) if isinstance(start, datetime) and isinstance(end, datetime) else None
    return Candidate(fields, str(row.get(NOTE) or ""), window)


def find(store: Store, mode: Mode, day: date, picks: dict[str, int], report: TextIO) -> object:
    """The cases file for the date, with each case's candidates listed in the report."""
    cases = BUS_CASES if mode is Mode.BUS else RAIL_CASES
    unknown = sorted(set(picks) - set(cases))
    if unknown:
        raise CaseError(f"{mode.value} has no case named {', '.join(map(repr, unknown))}")
    # DuckDB spills to a folder of the run's own, as inference does, since the
    # folder the script runs in may not be writable, and holds to inference's
    # memory limit, so a run fits beside the collector.
    with (
        TemporaryDirectory() as work,
        connect(Path(work) / "spill", DEFAULT_MEMORY_LIMIT_MB) as connection,
    ):
        connection.execute("SET VARIABLE day = ?", [day])
        finder = Finder(store, connection, Path(work))
        if mode is Mode.BUS:
            load_bus(finder, day)
        else:
            load_rail(finder, day)
        picked = [
            Picked(name, _pick(name, finder.candidates(name, query, day), picks, report))
            for name, query in cases.items()
        ]
    keep = bus_keep(picked) if mode is Mode.BUS else rail_keep(picked)
    return {
        "keep": keep,
        "cases": [{"name": each.name, **each.candidate.fields} for each in picked],
    }


def _pick(name: str, found: list[Candidate], picks: dict[str, int], report: TextIO) -> Candidate:
    """The candidate the picks name for the case, or its first, listed in the report."""
    number = picks.get(name, 1)
    if not 1 <= number <= len(found):
        raise CaseError(f"{name!r} has {len(found)} candidates, so there is no number {number}")
    report.write(f"{name}: {len(found)} candidates, picked {number}\n")
    for index, candidate in enumerate(found, start=1):
        if index <= LISTED or index == number:
            mark = "*" if index == number else " "
            fields = " ".join(f"{key}={value}" for key, value in candidate.fields.items())
            report.write(f"  {mark}{index:>3}  {fields}  ({candidate.note})\n")
    return found[number - 1]


def bus_keep(picked: Sequence[Picked]) -> dict[str, object]:
    return {"buses": sorted({each.candidate.fields["vid"] for each in picked})}


def rail_keep(picked: Sequence[Picked]) -> dict[str, object]:
    """Every picked trip's run, and the window of each headway, on the trip's line."""
    runs: set[tuple[str, str]] = set()
    windows: list[dict[str, str]] = []
    for each in picked:
        line, rn = each.candidate.fields["trip_key"].split(":")[1:3]
        runs.add((line, rn))
        if each.candidate.window is not None:
            windows.append(_window(line, *each.candidate.window))
    return {
        "runs": [{"line": line, "rn": rn} for line, rn in sorted(runs)],
        "windows": windows,
    }


def _window(line: str, previous: datetime, first: datetime) -> dict[str, str]:
    start = (previous - WINDOW_MARGIN).astimezone(CHICAGO)
    end = (first + WINDOW_MARGIN).astimezone(CHICAGO)
    return {"line": line, "start": start.isoformat(), "end": end.isoformat()}


def load_bus(finder: Finder, day: date) -> None:
    """The bus events, trips and pings, with the gaps in the pings and the pings off the route."""
    events = finder.source(event_key(Mode.BUS, day))
    finder.execute(f"CREATE TABLE bus AS SELECT * FROM read_parquet({events})")  # noqa: S608
    finder.execute(_BUS_TRIPS)
    dates = (day, day + timedelta(days=1))
    buses = ", ".join(finder.source(compacted_key(Feed.BUS_VEHICLES, each)) for each in dates)
    patterns = ", ".join(finder.source(compacted_key(Feed.BUS_PATTERNS, each)) for each in dates)
    finder.execute(_BUS_PINGS.format(buses=buses))
    finder.execute(_PING_GAPS)
    finder.execute(_DETOUR_PATTERNS.format(patterns=patterns))
    finder.execute(_OFF_ROUTE.format(patterns=patterns))


def load_rail(finder: Finder, day: date) -> None:
    """The rail events, trips and their cuts, the run's pings and the platforms' directions."""
    events = finder.source(event_key(Mode.RAIL, day))
    finder.execute(f"CREATE TABLE rail AS SELECT * FROM read_parquet({events})")  # noqa: S608
    dates = (day - timedelta(days=1), day, day + timedelta(days=1))
    trains = ", ".join(finder.source(compacted_key(Feed.TRAIN_POSITIONS, each)) for each in dates)
    finder.execute(_PINGS.format(trains=trains))
    version = finder.static_version(day)
    trips = finder.source(gtfs_table_key(version, "trips"))
    stop_times = finder.source(gtfs_table_key(version, "stop_times"))
    finder.execute(_PLATFORM_DIRECTIONS.format(trips=trips, stop_times=stop_times))
    finder.execute(_RAIL_TRIPS)
    finder.execute(_CUTS)


# Each bus trip with what the cases ask of it. A case's trip must be the only
# one of its bus and tatripid, since the tests look it up by those two.
_BUS_TRIPS = """
CREATE TABLE bus_trips AS
WITH events AS (
    SELECT *, split_part(trip_key, ':', 2) AS tatripid FROM bus
),
untimed AS (
    SELECT trip_key, min(stop_sequence) AS first_untimed, max(stop_sequence) AS last_untimed,
        count(*) AS untimed_stops
    FROM events WHERE arrival_dt IS NULL GROUP BY trip_key
),
trips AS (
    SELECT trip_key, any_value(vehicle_label) AS vid, any_value(tatripid) AS tatripid,
        any_value(trip_id) AS trip_id, count(*) AS stops, min(stop_sequence) AS first_seq,
        max(stop_sequence) AS last_seq,
        bool_and(arrival_dt IS NOT NULL) AS all_timed, bool_and(detoured) AS all_detoured,
        CAST(timezone('America/Chicago', list(arrival_dt ORDER BY stop_sequence)[1]) AS DATE)
            AS first_date,
        CAST(timezone('America/Chicago', list(departure_dt ORDER BY stop_sequence)[-1]) AS DATE)
            AS last_date
    FROM events GROUP BY trip_key
),
single AS (
    SELECT vid, tatripid FROM trips GROUP BY ALL HAVING count(*) = 1
)
SELECT t.*, u.first_untimed, u.last_untimed,
    coalesce(u.last_untimed - u.first_untimed + 1 = u.untimed_stops, false) AS one_untimed_run,
    b.departure_dt AS gap_start, a.arrival_dt AS gap_end,
    date_diff('second', b.departure_dt, a.arrival_dt) AS gap_seconds
FROM trips t
JOIN single USING (vid, tatripid)
LEFT JOIN untimed u USING (trip_key)
LEFT JOIN events b ON b.trip_key = t.trip_key AND b.stop_sequence = u.first_untimed - 1
LEFT JOIN events a ON a.trip_key = t.trip_key AND a.stop_sequence = u.last_untimed + 1
"""

# Each ping of a bus once, as its first poll saw it, with the bus's next ping.
# A ping polled on both sides of midnight is in two collection dates' files.
_BUS_PINGS = """
CREATE TABLE bus_pings AS
WITH unique_pings AS (
    SELECT vid, tatripid, pid, pdist, lat, lon, stsd, tmstmp_utc
    FROM read_parquet([{buses}])
    WHERE nullif(vid, '') IS NOT NULL AND tmstmp_utc IS NOT NULL
    QUALIFY row_number() OVER (PARTITION BY vid, tmstmp_utc ORDER BY poll_time_utc) = 1
)
SELECT *, lead(tmstmp_utc) OVER (PARTITION BY vid ORDER BY tmstmp_utc) AS next_time
FROM unique_pings
"""

# Each trip with one run of untimed stops and the longest wait between two of
# its bus's pings in a row, more than the gap limit apart, within that run.
_PING_GAPS = f"""
CREATE TABLE ping_gaps AS
SELECT t.trip_key, max(p.wait_seconds) AS ping_gap_seconds
FROM bus_trips t
JOIN (
    SELECT vid, tmstmp_utc, next_time,
        date_diff('second', tmstmp_utc, next_time) AS wait_seconds
    FROM bus_pings
    WHERE date_diff('second', tmstmp_utc, next_time) > {GAP_SECONDS}
) p ON p.vid = t.vid AND p.tmstmp_utc < t.gap_end AND p.next_time > t.gap_start
WHERE t.one_untimed_run
GROUP BY t.trip_key
"""  # noqa: S608

# Each pattern whose definition has a detour ID in any fetch.
_DETOUR_PATTERNS = """
CREATE TABLE detour_patterns AS
SELECT DISTINCT pid FROM read_parquet([{patterns}]) WHERE dtrid IS NOT NULL
"""

# Each trip whose stops are untimed from its first, with how many of its pings
# before it joined reported its pattern's start from off the route, and the
# furthest of them. A pattern's first stop is taken from its first fetch.
_OFF_ROUTE = f"""
CREATE TABLE off_route AS
WITH starts AS (
    SELECT t.trip_key, t.vid, t.tatripid, try_cast(f.pattern_id AS BIGINT) AS pid,
        CAST(strptime(split_part(t.trip_key, ':', 4), '%Y%m%dT%H%M%SZ') AS TIMESTAMPTZ)
            AS first_ping,
        j.arrival_dt AS joined
    FROM bus_trips t
    JOIN bus f ON f.trip_key = t.trip_key AND f.stop_sequence = t.first_seq
    JOIN bus j ON j.trip_key = t.trip_key AND j.stop_sequence = t.last_untimed + 1
    WHERE t.one_untimed_run AND t.first_untimed = t.first_seq
),
first_stops AS (
    SELECT pid, lat, lon FROM read_parquet([{{patterns}}])
    WHERE point_list = 'pt' AND typ = 'S'
    QUALIFY row_number() OVER (PARTITION BY pid ORDER BY poll_time_utc, seq) = 1
),
pings AS (
    SELECT s.trip_key, v.tmstmp_utc,
        {EARTH_RADIUS_FEET} * 2 * asin(least(1, sqrt(
            pow(sin(radians(try_cast(v.lat AS DOUBLE) - f.lat) / 2), 2)
            + cos(radians(f.lat)) * cos(radians(try_cast(v.lat AS DOUBLE)))
            * pow(sin(radians(try_cast(v.lon AS DOUBLE) - f.lon) / 2), 2)
        ))) AS feet
    FROM bus_pings v
    JOIN starts s ON v.vid = s.vid AND v.tatripid = s.tatripid AND v.pid = s.pid
        AND v.tmstmp_utc >= s.first_ping AND v.tmstmp_utc < s.joined
    JOIN first_stops f ON f.pid = s.pid
    WHERE v.pdist = 0
)
SELECT trip_key, count(*) AS off_route_pings, CAST(max(feet) AS BIGINT) AS furthest_feet
FROM pings WHERE feet > {OFF_ROUTE_FEET}
GROUP BY trip_key
"""  # noqa: S608

_BUS_PICK = "ORDER BY trip_id IS NULL, stops DESC, trip_key"
_BUS_FIELDS = "SELECT vid, tatripid, trip_key || ', ' || stops || ' stops'"

# Buses whose every pattern is wholly detoured or wholly not, with both kinds.
_DETOUR_BUSES = """
SELECT vehicle_label FROM (
    SELECT vehicle_label, pattern_id, bool_and(detoured) AS all_of, bool_or(detoured) AS any_of
    FROM bus GROUP BY ALL
)
GROUP BY vehicle_label
HAVING bool_and(all_of = any_of) AND bool_or(all_of) AND NOT bool_and(all_of)
"""

# Trips whose bus reported their pattern under their tatripid, where the
# pattern has a detour ID.
_PINGED_ON_DETOURS = """
SELECT DISTINCT t.trip_key
FROM bus_trips t
JOIN bus e ON e.trip_key = t.trip_key
JOIN bus_pings p ON p.vid = t.vid AND p.tatripid = t.tatripid
    AND p.pid = try_cast(e.pattern_id AS BIGINT)
JOIN detour_patterns d ON d.pid = p.pid
"""

# Trips whose bus reported their tatripid with the date as its stsd both
# before and after midnight in Chicago.
_PINGED_PAST_MIDNIGHT = """
SELECT t.trip_key
FROM bus_trips t
JOIN bus_pings p ON p.vid = t.vid AND p.tatripid = t.tatripid
WHERE p.stsd = strftime(getvariable('day'), '%Y-%m-%d')
GROUP BY t.trip_key
HAVING bool_or(CAST(timezone('America/Chicago', p.tmstmp_utc) AS DATE) = getvariable('day'))
    AND bool_or(CAST(timezone('America/Chicago', p.tmstmp_utc) AS DATE) > getvariable('day'))
"""

# Buses with an undetoured stop on a pattern that has a detour ID.
_UNDETOURED_ON_DETOURS = """
SELECT DISTINCT e.vehicle_label
FROM bus e JOIN detour_patterns d ON d.pid = try_cast(e.pattern_id AS BIGINT)
WHERE NOT e.detoured
"""

BUS_CASES = {
    "a detour": f"""
        {_BUS_FIELDS} AS note FROM bus_trips
        WHERE all_detoured AND vid IN ({_DETOUR_BUSES})
            AND trip_key IN ({_PINGED_ON_DETOURS}) AND vid NOT IN ({_UNDETOURED_ON_DETOURS})
        {_BUS_PICK}""",
    "a gap in the pings": f"""
        {_BUS_FIELDS} || ', ' || gap_seconds || ' s untimed, pings ' || ping_gap_seconds
            || ' s apart' AS note
        FROM bus_trips JOIN ping_gaps USING (trip_key)
        WHERE one_untimed_run AND gap_seconds > {GAP_SECONDS} {_BUS_PICK}""",
    "a trip past midnight": f"""
        {_BUS_FIELDS} || ', ends ' || last_date AS note FROM bus_trips
        WHERE all_timed AND first_date = getvariable('day') AND last_date > first_date
            AND trip_key IN ({_PINGED_PAST_MIDNIGHT})
        {_BUS_PICK}""",
    "a bus off its route": f"""
        {_BUS_FIELDS} || ', joins at stop ' || (last_untimed + 1) || ', '
            || off_route_pings || ' pings off its route, up to ' || furthest_feet
            || ' ft from its first stop' AS note
        FROM bus_trips JOIN off_route USING (trip_key)
        WHERE first_untimed = first_seq AND last_untimed < last_seq AND off_route_pings >= 2
        {_BUS_PICK}""",
}

# Each ping that can place a train, once, as its first poll saw it, with the
# pings either side of it in its run. A ping polled on both sides of midnight
# is in two collection dates' files.
_PINGS = """
CREATE TABLE pings AS
WITH unique_pings AS (
    SELECT line, rn, prdt_utc, "nextStaId" AS station, nullif("nextStpId", '') AS platform,
        "destNm" AS destination
    FROM read_parquet([{trains}])
    WHERE nullif(line, '') IS NOT NULL AND nullif(rn, '') IS NOT NULL
        AND prdt_utc IS NOT NULL AND nullif("nextStaId", '') IS NOT NULL
    QUALIFY row_number() OVER (PARTITION BY line, rn, prdt_utc ORDER BY poll_time_utc) = 1
)
SELECT *,
    lead(prdt_utc) OVER run_order AS next_time,
    lead(station) OVER run_order AS next_station,
    lag(prdt_utc) OVER run_order AS previous_time,
    lag(destination) OVER run_order AS previous_destination
FROM unique_pings
WINDOW run_order AS (PARTITION BY line, rn ORDER BY prdt_utc)
"""

_PLATFORM_DIRECTIONS = """
CREATE TABLE platform_directions AS
SELECT st.stop_id, list(DISTINCT CAST(t.direction_id AS INTEGER)) AS directions
FROM read_parquet({stop_times}) st JOIN read_parquet({trips}) t USING (trip_id)
WHERE st.stop_id IN (SELECT stop_id FROM rail)
GROUP BY st.stop_id
"""

# Each rail trip with what the cases ask of it, and the run's next trip. A
# trip's first and last values come from a list in stop order, since arg_min
# and arg_max skip nulls.
_RAIL_TRIPS = """
CREATE TABLE rail_trips AS
WITH trips AS (
    SELECT trip_key, split_part(trip_key, ':', 2) AS line, split_part(trip_key, ':', 3) AS rn,
        timezone('UTC', strptime(split_part(trip_key, ':', 4), '%Y%m%dT%H%M%SZ')) AS trip_start,
        any_value(trip_id) AS trip_id, count(*) AS stops,
        bool_and(arrival_dt IS NOT NULL) AS all_timed,
        count(*) FILTER (WHERE arrival_dt IS NULL) AS untimed_stops,
        list(DISTINCT direction_id ORDER BY direction_id) AS directions,
        list(stop_id ORDER BY stop_sequence) AS stops_passed,
        list(arrival_dt ORDER BY stop_sequence)[1] AS first_arrival,
        list(arrival_dt ORDER BY stop_sequence)[-1] AS last_arrival,
        list(arrival_dt ORDER BY stop_sequence)[-1] IS NOT NULL AS last_timed,
        list(stop_id ORDER BY stop_sequence)[1] AS first_stop,
        list(headway_seconds ORDER BY stop_sequence)[1] AS first_headway
    FROM rail GROUP BY trip_key
)
SELECT *, lead(trip_key) OVER (PARTITION BY line, rn ORDER BY trip_start) AS next_trip_key
FROM trips
"""

# Why each trip starts where it does, from its first ping and the ping before
# it in its run, in the order the cuts are tried.
_CUTS = """
CREATE TABLE cuts AS
SELECT t.trip_key, p.previous_destination, p.destination,
    date_diff('second', p.previous_time, p.prdt_utc) AS wait_seconds,
    CASE
        WHEN p.previous_time IS NULL THEN 'first ping'
        WHEN date_diff('second', p.previous_time, p.prdt_utc) > 1800 THEN 'out of service'
        WHEN p.destination IS DISTINCT FROM p.previous_destination
            AND p.previous_destination IS DISTINCT FROM 'Loop' THEN 'destination'
        ELSE 'repeat'
    END AS cause
FROM rail_trips t
JOIN pings p ON p.line = t.line AND p.rn = t.rn AND p.prdt_utc = t.trip_start
"""

_RAIL_PICK = "ORDER BY a.trip_id IS NULL, a.stops DESC, a.trip_key"

RAIL_CASES = {
    "a run that changes destination": f"""
        SELECT a.trip_key, a.next_trip_key,
            c.previous_destination || ' to ' || c.destination || ' after '
                || c.wait_seconds || ' s' AS note
        FROM rail_trips a
        JOIN rail_trips b ON b.trip_key = a.next_trip_key
        JOIN cuts c ON c.trip_key = b.trip_key
        WHERE c.cause = 'destination' AND a.all_timed AND a.directions <> b.directions
            AND b.first_arrival > a.last_arrival
        {_RAIL_PICK}""",  # noqa: S608
    "a trip past midnight": f"""
        SELECT a.trip_key, a.first_arrival || ' to ' || a.last_arrival AS note
        FROM rail_trips a
        WHERE a.all_timed
            AND CAST(timezone('America/Chicago', a.first_arrival) AS DATE) = getvariable('day')
            AND CAST(timezone('America/Chicago', a.last_arrival) AS DATE) > getvariable('day')
        {_RAIL_PICK}""",  # noqa: S608
    "a gap in the pings": f"""
        SELECT a.trip_key,
            'pings ' || max(date_diff('second', p.prdt_utc, p.next_time)) || ' s apart at '
                || any_value(e.stop_id) AS note
        FROM rail_trips a
        JOIN rail e ON e.trip_key = a.trip_key AND e.arrival_dt IS NULL
        JOIN rail b ON b.trip_key = a.trip_key AND b.stop_sequence = e.stop_sequence - 1
        JOIN rail c ON c.trip_key = a.trip_key AND c.stop_sequence = e.stop_sequence + 1
        JOIN pings p ON p.line = a.line AND p.rn = a.rn AND p.platform = e.stop_id
            AND p.prdt_utc BETWEEN b.arrival_dt AND c.arrival_dt
            AND p.next_station <> p.station
            AND date_diff('second', p.prdt_utc, p.next_time) > 120
        WHERE a.untimed_stops = 1
        GROUP BY a.trip_key, a.trip_id, a.stops
        {_RAIL_PICK}""",  # noqa: S608
    "a run moving to another train": f"""
        SELECT a.trip_key, a.next_trip_key,
            'back to ' || b.first_stop || ' after ' || c.wait_seconds || ' s' AS note
        FROM rail_trips a
        JOIN rail_trips b ON b.trip_key = a.next_trip_key
        JOIN cuts c ON c.trip_key = b.trip_key
        WHERE c.cause = 'repeat' AND NOT a.last_timed
            AND len(b.stops_passed) >= 2 AND list_has_all(a.stops_passed, b.stops_passed[1:2])
        {_RAIL_PICK}""",  # noqa: S608
    "a headway across midnight": f"""
        SELECT a.trip_key, a.first_stop AS stop_id,
            a.first_arrival - to_seconds(a.first_headway) AS window_start,
            a.first_arrival AS window_end,
            a.first_headway || ' s after the train before, at ' || a.first_arrival AS note
        FROM rail_trips a
        WHERE a.first_headway IS NOT NULL
            AND CAST(timezone('America/Chicago', a.first_arrival) AS DATE) = getvariable('day')
            AND CAST(timezone('America/Chicago', a.first_arrival - to_seconds(a.first_headway))
                AS DATE) < getvariable('day')
        {_RAIL_PICK}""",  # noqa: S608
    "platforms that disagree": f"""
        SELECT a.trip_key, min(e.stop_id) AS stop_id,
            'direction ' || a.directions[1] || ' at ' || min(e.stop_id) AS note
        FROM rail_trips a
        JOIN rail e ON e.trip_key = a.trip_key
        JOIN platform_directions p ON p.stop_id = e.stop_id
        WHERE len(a.directions) = 1 AND a.directions[1] IS NOT NULL
            AND p.directions = [1 - a.directions[1]]
        GROUP BY a.trip_key, a.trip_id, a.stops, a.directions
        {_RAIL_PICK}""",  # noqa: S608
}


def parse_pick(text: str) -> tuple[str, int]:
    """Read a pick written as the case name, an equals sign and a candidate's number."""
    name, _, number = text.rpartition("=")
    if not name or not number.isdigit():
        raise argparse.ArgumentTypeError(f"a pick must read 'case name=number', not {text!r}")
    return name, int(number)


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("mode", type=Mode, choices=list(Mode), help="bus or rail")
    parser.add_argument("day", type=date.fromisoformat, help="service date, as YYYY-MM-DD")
    parser.add_argument(
        "--pick",
        type=parse_pick,
        action="append",
        default=[],
        help="take another candidate for a case, as 'a gap in the pings=2'",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    arguments = parse_arguments(argv)
    if sys.stdout.isatty():
        sys.stderr.write(
            "the cases file goes to stdout, so send it to a file, as in > cases.json\n"
        )
        return 2
    store = S3Settings().private_store()
    try:
        document = find(store, arguments.mode, arguments.day, dict(arguments.pick), sys.stderr)
    except CaseError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.write(json.dumps(document, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
