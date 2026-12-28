"""List the trains on the website's home page chart from a published rail events file.

The chart shows southbound Red Line trains for a few hours of one service date,
with time across and stations down. Each train has its arrival at each station
and the wait before it, exactly as the file gives them, and null where the file
has none. The site fetches the list at run time and shows no chart when it is
missing, so the repository never holds CTA's data.

A station is placed down the chart by the median running time to it from the
first station, so an ordinary train draws as a nearly straight line. A train is
listed when it arrives at any of the stations within the chart's hours, with all
of its arrivals, so its line can run on past the chart's edges.

Reads Parquet with DuckDB, so it runs in the workspace's environment.
"""

import argparse
import datetime
import json
import statistics
import sys
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

DESCRIPTION = __doc__.split("\n\n")[0] if __doc__ else ""

CHICAGO = ZoneInfo("America/Chicago")
ROUTE_ID = "Red"
DIRECTION_ID = 0
LINE = {"name": "Red", "color": "#C60C30", "toward": "95th"}
START_HOUR = 16
END_HOUR = 21
# GTFS parent stations in running order. The ends of the line are left out, since the
# feeds give no arrivals there in this direction.
STATIONS = (
    ("40100", "Morse"),
    ("41300", "Loyola"),
    ("40760", "Granville"),
    ("40880", "Thorndale"),
    ("41380", "Bryn Mawr"),
    ("40340", "Berwyn"),
    ("41200", "Argyle"),
    ("40770", "Lawrence"),
    ("40540", "Wilson"),
    ("40080", "Sheridan"),
    ("41420", "Addison"),
    ("41320", "Belmont"),
    ("41220", "Fullerton"),
    ("40650", "North/Clybourn"),
    ("40630", "Clark/Division"),
    ("41450", "Chicago"),
    ("40330", "Grand"),
    ("41660", "Lake"),
    ("41090", "Monroe"),
    ("40560", "Jackson"),
    ("41490", "Harrison"),
    ("41400", "Roosevelt"),
    ("41000", "Cermak-Chinatown"),
    ("40190", "Sox-35th"),
    ("41230", "47th"),
    ("41170", "Garfield"),
    ("40910", "63rd"),
    ("40990", "69th"),
    ("40240", "79th"),
    ("41430", "87th"),
)

ARRIVALS_SQL = """
    SELECT trip_key, parent_station, epoch(arrival_dt)::BIGINT, headway_seconds
    FROM read_parquet(?)
    WHERE route_id = ? AND direction_id = ? AND arrival_dt IS NOT NULL
    ORDER BY trip_key, stop_sequence
"""


class ChartError(Exception):
    """The events file lacks something the chart needs."""


@dataclass(frozen=True)
class Arrival:
    """One train's arrival at one station, in seconds from the start of the chart."""

    seconds: int
    wait: int | None


# A train's arrivals, by parent station.
Train = dict[str, Arrival]


def main(argv: Sequence[str]) -> int:
    arguments = parse_arguments(argv)
    chart = build_chart(arguments.events)
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(json.dumps(chart, separators=(",", ":")), encoding="utf-8")
    sys.stdout.write(f"listed the chart's trains on {chart['serviceDate']}\n")
    return 0


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("events", type=Path, help="a published rail events file")
    parser.add_argument("output", type=Path, help="where to write the chart's JSON")
    return parser.parse_args(argv)


def build_chart(events: Path) -> dict[str, object]:
    """Return the chart's JSON content."""
    with duckdb.connect() as connection:
        service_date = read_service_date(connection, events)
        trains = read_trains(connection, events, chart_start(service_date))
    shown = sorted(filter(is_on_chart, trains), key=first_arrival)
    if not shown:
        raise ChartError(
            f"the events file must have {ROUTE_ID} trains in direction {DIRECTION_ID} "
            f"from {START_HOUR}:00 to {END_HOUR}:00 on {service_date}"
        )
    return {
        "serviceDate": service_date.isoformat(),
        "startHour": START_HOUR,
        "endHour": END_HOUR,
        "line": LINE,
        "stations": [
            {"name": name, "seconds": running_seconds(shown, station_id)}
            for station_id, name in STATIONS
        ],
        "trains": [train_json(train) for train in shown],
    }


def read_service_date(connection: duckdb.DuckDBPyConnection, events: Path) -> datetime.date:
    rows = connection.execute(
        "SELECT DISTINCT service_date FROM read_parquet(?)", [str(events)]
    ).fetchall()
    if len(rows) != 1 or not isinstance(rows[0][0], datetime.date):
        raise ChartError(f"the events file must hold one service date, got {len(rows)}")
    return rows[0][0]


def chart_start(service_date: datetime.date) -> int:
    """Return the start of the chart as seconds since the Unix epoch."""
    start = datetime.datetime.combine(service_date, datetime.time(START_HOUR), CHICAGO)
    return int(start.timestamp())


def read_trains(connection: duckdb.DuckDBPyConnection, events: Path, start: int) -> list[Train]:
    """Return each train's arrivals, keeping the first when it reaches a station twice."""
    trains: dict[str, Train] = defaultdict(dict)
    rows = connection.execute(ARRIVALS_SQL, [str(events), ROUTE_ID, DIRECTION_ID]).fetchall()
    for trip_key, station_id, seconds, wait in rows:
        trains[trip_key].setdefault(station_id, Arrival(seconds - start, wait))
    return list(trains.values())


def is_on_chart(train: Train) -> bool:
    length = (END_HOUR - START_HOUR) * 3600
    return any(0 <= arrival.seconds <= length for arrival in chart_arrivals(train))


def first_arrival(train: Train) -> int:
    return min(arrival.seconds for arrival in chart_arrivals(train))


def chart_arrivals(train: Train) -> list[Arrival]:
    return [train[station_id] for station_id, _name in STATIONS if station_id in train]


def running_seconds(trains: list[Train], station_id: str) -> int:
    """Return the median seconds trains took from the first station to this one."""
    first_id, _name = STATIONS[0]
    times = [
        train[station_id].seconds - train[first_id].seconds
        for train in trains
        if first_id in train and station_id in train
    ]
    if not times:
        raise ChartError(f"no train has times at both station {first_id} and station {station_id}")
    return round(statistics.median(times))


def train_json(train: Train) -> dict[str, list[int | None]]:
    """Return the train's arrivals and waits in the order of STATIONS."""
    arrivals = [train.get(station_id) for station_id, _name in STATIONS]
    return {
        "arrivals": [arrival.seconds if arrival else None for arrival in arrivals],
        "waits": [arrival.wait if arrival else None for arrival in arrivals],
    }


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
