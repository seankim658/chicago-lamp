from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_infer.inputs import InputFiles
from lamp_infer.rail_arrivals import build_rail_arrivals
from lamp_infer.rail_gtfs import load_rail_gtfs_ids
from lamp_infer.rail_headways import RailHeadwayCounts, build_rail_headways
from lamp_infer.rail_trips import build_rail_trip_pings
from lamp_infer.tables import (
    GTFS_RAIL_PLATFORMS,
    GTFS_RAIL_ROUTE_STATIONS,
    GTFS_RAIL_ROUTES,
    RAIL_HEADWAYS,
    RAIL_STATION_ARRIVALS,
)
from lamp_storage import LocalStore

DAY = date(2026, 11, 27)
# Midnight at the start of DAY in Chicago.
MIDNIGHT = datetime(2026, 11, 27, 6, tzinfo=UTC)
# 6 a.m. in Chicago on DAY.
MORNING = datetime(2026, 11, 27, 12, tzinfo=UTC)
STATIONS = ("Wilson", "Sheridan", "Addison", "Belmont")

TrainConnection = Callable[..., duckdb.DuckDBPyConnection]
Ping = dict[str, object]
# A train's run, the platform of an arrival and its headway.
Headway = tuple[str, str, int | None]
Headways = Callable[..., tuple[list[Headway], RailHeadwayCounts]]


def ping(rn: str, seconds: int, station: str, **fields: object) -> Ping:
    """A Red Line ping prdt seconds after MORNING, heading for the station's southbound platform."""
    instant = MORNING + timedelta(seconds=seconds)
    values: Ping = {
        "line": "red",
        "rn": rn,
        "prdt_utc": instant,
        "poll_time_utc": instant,
        "raw_path": f"raw/{rn}/{seconds}",
        "nextStaId": station,
        "nextStpId": f"{station} south",
        "destNm": "95th/Dan Ryan",
    }
    return {**values, **fields}


def train(rn: str, start: int, step: int = 30, **fields: object) -> list[Ping]:
    """A train calling at every station, its pings step seconds apart from start seconds."""
    return [
        ping(rn, start + index * step, station, **fields) for index, station in enumerate(STATIONS)
    ]


@pytest.fixture
def headways(train_connection: TrainConnection, store: LocalStore, tmp_path: Path) -> Headways:
    """Work out the headways of the pings, with every station a Red Line station."""

    def run(
        *pings: Ping, platforms: Sequence[str] | None = None
    ) -> tuple[list[Headway], RailHeadwayCounts]:
        connection = train_connection(*pings)
        load_rail_gtfs_ids(connection, InputFiles(store, connection, tmp_path), None)
        _add_red_line(connection, platforms)
        build_rail_trip_pings(connection, DAY)
        build_rail_arrivals(connection)
        counts = build_rail_headways(connection)
        # The table names are constants, so nothing is injected.
        rows = connection.execute(
            f"SELECT a.rn, a.platform, h.headway_seconds FROM {RAIL_STATION_ARRIVALS} a "  # noqa: S608
            f"LEFT JOIN {RAIL_HEADWAYS} h USING (trip_key, arrival_seq) "
            "WHERE a.station = 'Wilson' ORDER BY a.arrival_dt, a.rn"
        ).fetchall()
        return rows, counts

    return run


def _add_red_line(connection: duckdb.DuckDBPyConnection, platforms: Sequence[str] | None) -> None:
    # The table names are constants, so nothing is injected.
    connection.execute(f"INSERT INTO {GTFS_RAIL_ROUTES} VALUES ('Red')")  # noqa: S608
    for station in STATIONS:
        connection.execute(
            f"INSERT INTO {GTFS_RAIL_ROUTE_STATIONS} VALUES ('Red', ?)",  # noqa: S608
            [station],
        )
    if platforms is None:
        platforms = [f"{station} {side}" for station in STATIONS for side in ("north", "south")]
    for platform in platforms:
        station = platform.split(" ")[0]
        connection.execute(
            f"INSERT INTO {GTFS_RAIL_PLATFORMS} VALUES (?, ?)",  # noqa: S608
            [platform, station],
        )


def test_an_arrival_follows_the_previous_train_at_the_platform(headways: Headways) -> None:
    rows, counts = headways(*train("801", 0), *train("802", 300))

    assert rows == [("801", "Wilson south", None), ("802", "Wilson south", 300)]
    # Each train arrives timed at three stations, and the second has a headway at each.
    assert counts == RailHeadwayCounts(
        timed_arrivals=6,
        headways=3,
        without_route_or_platform=0,
        first_at_platform=3,
        unseen_train_between=0,
        other_service_date_between=0,
    )


def test_a_train_at_the_other_platform_of_a_station_does_not_count(headways: Headways) -> None:
    northbound = [{**each, "nextStpId": f"{each['nextStaId']} north"} for each in train("901", 120)]

    rows, _ = headways(*train("801", 0), *northbound, *train("802", 300))

    assert rows == [
        ("801", "Wilson south", None),
        ("901", "Wilson north", None),
        ("802", "Wilson south", 300),
    ]


def test_trains_arriving_in_the_same_second_follow_in_trip_order(headways: Headways) -> None:
    rows, _ = headways(*train("801", 0), *train("802", 0))

    assert rows == [("801", "Wilson south", None), ("802", "Wilson south", 0)]


def test_an_arrival_without_a_gtfs_platform_has_no_headway(headways: Headways) -> None:
    platforms = ["Sheridan south", "Addison south", "Belmont south"]

    rows, counts = headways(*train("801", 0), *train("802", 300), platforms=platforms)

    assert rows == [("801", "Wilson south", None), ("802", "Wilson south", None)]
    assert counts.without_route_or_platform == 2


def test_a_train_whose_arrival_has_no_time_between_the_two_nulls_the_headway(
    headways: Headways,
) -> None:
    # Pings 200 seconds apart leave this train's arrival at Wilson with no time.
    unseen = [ping("803", 100, "Wilson"), *train("803", 300)[1:]]

    rows, counts = headways(*train("801", 0), *unseen, *train("802", 400))

    assert ("802", "Wilson south", None) in rows
    assert counts.unseen_train_between == 1


def test_a_train_whose_unknown_arrival_falls_outside_the_two_leaves_the_headway(
    headways: Headways,
) -> None:
    unseen = [ping("803", 1000, "Wilson"), *train("803", 1200)[1:]]

    rows, _ = headways(*train("801", 0), *train("802", 300), *unseen)

    assert ("802", "Wilson south", 300) in rows


def test_a_trip_of_another_service_date_on_the_line_between_nulls_the_headway(
    headways: Headways,
) -> None:
    # A train that left before midnight, at stations north of Wilson until after the two.
    before = int((MIDNIGHT - MORNING).total_seconds())
    late = [ping("900", before - 300 + index * 60, "Howard") for index in range(16)]
    first = train("801", before + 60)
    second = train("802", before + 360)

    rows, counts = headways(*late, *first, *second)

    assert rows == [("801", "Wilson south", None), ("802", "Wilson south", None)]
    assert counts.other_service_date_between == 3


@pytest.mark.parametrize(("next_after", "headway"), [(90, None), (200, 300)])
def test_another_dates_trip_runs_on_to_its_runs_next_ping_only_within_two_minutes(
    headways: Headways, next_after: int, headway: int | None
) -> None:
    before = int((MIDNIGHT - MORNING).total_seconds())
    # The trip's last ping is at 11:59 p.m., and the run's next starts a trip of the date.
    late = [
        ping("900", before - 300, "Jarvis", destNm="Howard"),
        ping("900", before - 60, "Howard", destNm="Howard"),
        ping("900", before - 60 + next_after, "Jarvis"),
    ]
    # Arrivals at Wilson 10 and 310 seconds after midnight.
    first = train("801", before, step=20)
    second = train("802", before + 300, step=20)

    rows, _ = headways(*late, *first, *second)

    assert rows == [("801", "Wilson south", None), ("802", "Wilson south", headway)]
