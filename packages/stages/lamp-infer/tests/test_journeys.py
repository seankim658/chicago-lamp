from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
from lamp_infer.inputs import InputFiles
from lamp_infer.journeys import JourneyCounts, build_segment_journeys
from lamp_infer.patterns import find_segment_patterns
from lamp_infer.tables import BUS_SEGMENT_JOURNEYS
from lamp_infer.trips import build_trip_pings
from lamp_storage import LocalStore

DAY = date(2026, 11, 27)
# 10 pm on 27 November in Chicago.
EVENING = datetime(2026, 11, 28, 4, 0, tzinfo=UTC)

Row = dict[str, object]
MakeConnection = Callable[..., duckdb.DuckDBPyConnection]
PutPatterns = Callable[..., None]


def at(minute: int) -> datetime:
    return EVENING + timedelta(minutes=minute)


def ping(minute: int, pdist: int, *, pid: int = 501, vid: str = "1001") -> Row:
    trip = {"tatripid": "T1", "stsd": DAY.isoformat(), "vid": vid, "pid": pid, "rt": "22"}
    return {"poll_time_utc": at(minute), "tmstmp_utc": at(minute), "pdist": pdist, **trip}


def stop(pid: int, rtdir: str | None) -> Row:
    """One stop of the pattern, which is all a pattern needs to give its direction."""
    point = {"pid": pid, "rtdir": rtdir, "point_list": "pt", "seq": 1, "typ": "S"}
    return {**point, "stpid": f"S{pid}", "pdist": 0.0}


def journeys(
    ping_connection: MakeConnection,
    store: LocalStore,
    tmp_path: Path,
    *pings: Row,
) -> tuple[list[tuple[object, ...]], JourneyCounts]:
    """Each segment's journey start after building the date's journeys, and the counts."""
    connection = ping_connection(*pings)
    build_trip_pings(connection, DAY)
    folder = tmp_path / "downloads"
    folder.mkdir(exist_ok=True)
    find_segment_patterns(connection, InputFiles(store, connection, folder))
    counts = build_segment_journeys(connection)
    # The table name is a constant, so nothing is injected.
    query = f"SELECT vid, segment, journey_start FROM {BUS_SEGMENT_JOURNEYS}"  # noqa: S608
    return connection.execute(query).fetchall(), counts


def test_a_change_of_pattern_in_the_same_direction_stays_in_one_journey(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(501, "Northbound"), stop(502, "Northbound"))

    found, counts = journeys(
        ping_connection, store, tmp_path, ping(0, 0), ping(1, 900), ping(2, 100, pid=502)
    )

    assert found == [("1001", 1, at(0)), ("1001", 2, at(0))]
    assert counts == JourneyCounts(journeys=1, direction_changes=0, unknown_directions=0)


def test_a_change_of_direction_starts_a_new_journey_named_by_its_first_ping(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(501, "Northbound"), stop(502, "Southbound"))

    found, counts = journeys(
        ping_connection, store, tmp_path, ping(0, 0), ping(1, 900), ping(2, 100, pid=502)
    )

    assert found == [("1001", 1, at(0)), ("1001", 2, at(2))]
    assert counts == JourneyCounts(journeys=2, direction_changes=1, unknown_directions=0)


def test_a_change_to_or_from_an_unknown_direction_starts_a_new_journey(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(501, "Northbound"), stop(502, None))

    found, counts = journeys(
        ping_connection,
        store,
        tmp_path,
        ping(0, 0),
        ping(1, 100, pid=502),
        ping(2, 200),
    )

    assert found == [("1001", 1, at(0)), ("1001", 2, at(1)), ("1001", 3, at(2))]
    assert counts == JourneyCounts(journeys=3, direction_changes=0, unknown_directions=2)


def test_a_restart_starts_a_new_journey_even_on_the_same_pattern(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(501, "Northbound"))

    found, counts = journeys(
        ping_connection, store, tmp_path, ping(0, 0), ping(1, 6000), ping(20, 0)
    )

    assert found == [("1001", 1, at(0)), ("1001", 2, at(20))]
    assert counts == JourneyCounts(journeys=2, direction_changes=0, unknown_directions=0)


def test_each_bus_has_its_own_journeys(
    ping_connection: MakeConnection, store: LocalStore, tmp_path: Path, put_patterns: PutPatterns
) -> None:
    put_patterns(DAY, stop(501, "Northbound"))

    found, counts = journeys(
        ping_connection, store, tmp_path, ping(0, 0), ping(1, 0, vid="2002"), ping(2, 400)
    )

    assert found == [("1001", 1, at(0)), ("2002", 1, at(1))]
    assert counts.journeys == 2
