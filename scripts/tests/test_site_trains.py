import json
from pathlib import Path

import duckdb
import pytest
from site_trains import STATIONS, ChartError, build_chart, main

MORSE = STATIONS[0][0]
LOYOLA = STATIONS[1][0]
MINUTE = 60

# One event as its trip, station, minutes after 4 p.m., wait in seconds, route and direction.
Event = tuple[str, str, float | None, int | None, str, int]


def event(
    trip: str,
    station: str,
    minutes: float | None,
    wait: int | None = None,
    route_id: str = "Red",
    direction_id: int = 0,
) -> Event:
    return (trip, station, minutes, wait, route_id, direction_id)


def full_run(trip: str, start: float) -> list[Event]:
    """A train that takes two minutes between stations."""
    return [
        event(trip, station_id, start + 2 * index)
        for index, (station_id, _name) in enumerate(STATIONS)
    ]


def write_events(path: Path, events: list[Event], service_date: str = "2026-12-23") -> Path:
    with duckdb.connect() as connection:
        connection.execute("SET TimeZone = 'America/Chicago'")
        connection.execute(
            "CREATE TABLE events (service_date DATE, trip_key VARCHAR, stop_sequence BIGINT,"
            " parent_station VARCHAR, arrival_dt TIMESTAMPTZ, headway_seconds BIGINT,"
            " route_id VARCHAR, direction_id BIGINT)"
        )
        for sequence, (trip, station, minutes, wait, route_id, direction_id) in enumerate(events):
            connection.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?,"
                " ?::DATE::TIMESTAMPTZ + to_hours(16) + to_seconds(?), ?, ?, ?)",
                [
                    service_date,
                    trip,
                    sequence,
                    station,
                    service_date,
                    None if minutes is None else minutes * MINUTE,
                    wait,
                    route_id,
                    direction_id,
                ],
            )
        connection.table("events").write_parquet(str(path))
    return path


def trains_of(path: Path) -> list[dict[str, list[int | None]]]:
    trains = build_chart(path)["trains"]
    assert isinstance(trains, list)
    return trains


def test_arrivals_and_waits_are_the_files_own_in_seconds(tmp_path: Path) -> None:
    events = [*full_run("a", 0), event("b", MORSE, 12.5, 750), event("b", LOYOLA, 14, None)]

    train = trains_of(write_events(tmp_path / "rail.parquet", events))[1]

    assert train["arrivals"][:3] == [750, 840, None]
    assert train["waits"][:3] == [750, None, None]


def test_an_arrival_without_a_time_is_null(tmp_path: Path) -> None:
    events = [*full_run("a", 0), event("b", MORSE, 10), event("b", LOYOLA, None)]

    train = trains_of(write_events(tmp_path / "rail.parquet", events))[1]

    assert train["arrivals"][:2] == [600, None]


def test_a_train_that_reaches_a_station_twice_keeps_its_first_arrival(tmp_path: Path) -> None:
    events = [*full_run("a", 0), event("b", MORSE, 10), event("b", MORSE, 16)]

    train = trains_of(write_events(tmp_path / "rail.parquet", events))[1]

    assert train["arrivals"][0] == 600


def test_a_train_that_starts_before_the_chart_keeps_its_earlier_arrivals(tmp_path: Path) -> None:
    train = trains_of(write_events(tmp_path / "rail.parquet", full_run("a", -10)))[0]

    assert train["arrivals"][:2] == [-600, -480]


def test_trains_outside_the_chart_are_left_out(tmp_path: Path) -> None:
    events = [
        *full_run("shown", 0),
        event("too early", MORSE, -5),
        event("too late", MORSE, 301),
        event("northbound", MORSE, 5, direction_id=1),
        event("another line", MORSE, 5, route_id="Brn"),
        event("elsewhere on the line", "40900", 5),
    ]

    assert len(trains_of(write_events(tmp_path / "rail.parquet", events))) == 1


def test_trains_are_listed_in_the_order_they_first_arrive(tmp_path: Path) -> None:
    events = [*full_run("a", 20), *full_run("b", 5)]

    trains = trains_of(write_events(tmp_path / "rail.parquet", events))

    assert [train["arrivals"][0] for train in trains] == [300, 1200]


def test_stations_are_placed_by_the_median_time_from_the_first(tmp_path: Path) -> None:
    slow = [event("slow", MORSE, 30), event("slow", LOYOLA, 60)]
    quick = [event("quick", MORSE, 90), event("quick", LOYOLA, 91)]

    chart = build_chart(write_events(tmp_path / "rail.parquet", [*full_run("a", 0), *slow, *quick]))

    stations = chart["stations"]
    assert isinstance(stations, list)
    assert stations[:2] == [{"name": "Morse", "seconds": 0}, {"name": "Loyola", "seconds": 120}]


def test_a_station_no_train_can_place_is_named(tmp_path: Path) -> None:
    path = write_events(tmp_path / "rail.parquet", [event("a", MORSE, 0)])

    with pytest.raises(ChartError, match=LOYOLA):
        build_chart(path)


def test_a_file_without_trains_in_the_charts_hours_is_refused(tmp_path: Path) -> None:
    path = write_events(tmp_path / "rail.parquet", full_run("a", 400))

    with pytest.raises(ChartError, match="2026-12-23"):
        build_chart(path)


def test_an_empty_file_is_refused(tmp_path: Path) -> None:
    path = write_events(tmp_path / "rail.parquet", [])

    with pytest.raises(ChartError, match="one service date, got 0"):
        build_chart(path)


def test_main_writes_the_chart_as_json(tmp_path: Path) -> None:
    events = write_events(tmp_path / "rail.parquet", full_run("a", 0))
    output = tmp_path / "static" / "trains.json"

    assert main([str(events), str(output)]) == 0

    chart = json.loads(output.read_text(encoding="utf-8"))
    assert set(chart) == {"serviceDate", "startHour", "endHour", "line", "stations", "trains"}
    assert chart["serviceDate"] == "2026-12-23"
