import logging
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from lamp_infer.day import DayInference, ModeWork, Workspace, Written
from lamp_infer.rail_day import GatheredRailDay, RailGathering
from lamp_infer.tables import RAIL_PINGS
from lamp_storage import LocalStore

BEFORE = date(2026, 11, 26)
DAY = date(2026, 11, 27)
NEXT = date(2026, 11, 28)
VERSION = "ddbf306e" + "0" * 56

PutTrains = Callable[..., None]
PutServiceDates = Callable[[Sequence[tuple[date, str]]], None]


def train(rn: str, instant: datetime) -> dict[str, object]:
    fields = {"line": "red", "rn": rn, "nextStaId": "40900", "destNm": "Howard"}
    return {**fields, "prdt_utc": instant, "poll_time_utc": instant}


class RecordingOutput:
    """An output that notes the train pings and GTFS version it was given to read."""

    def __init__(self) -> None:
        self.seen: list[tuple[str | None, list[tuple[date, str]]]] = []

    @property
    def name(self) -> str:
        return "recording"

    def write(self, gathered: GatheredRailDay) -> Written:
        # The view name is a constant, so nothing is injected.
        pings = gathered.connection.execute(
            f"SELECT collection_date, rn FROM {RAIL_PINGS} ORDER BY ALL"  # noqa: S608
        ).fetchall()
        self.seen.append((gathered.static_version, pings))
        return Written("events/rail/recorded.parquet", len(pings))


def infer(store: LocalStore, work_dir: Path, output: RecordingOutput) -> bool:
    rail = ModeWork(RailGathering(store), [output])
    return DayInference(Workspace(work_dir), [rail]).infer(DAY)


@pytest.fixture
def three_dates(put_trains: PutTrains, put_positions: PutTrains) -> None:
    put_trains(BEFORE, train("801", datetime(2026, 11, 27, 5, 50, tzinfo=UTC)))
    put_trains(DAY, train("802", datetime(2026, 11, 27, 18, tzinfo=UTC)))
    put_trains(NEXT, train("803", datetime(2026, 11, 28, 18, tzinfo=UTC)))
    put_positions(DAY)
    put_positions(NEXT)


@pytest.mark.usefixtures("three_dates")
def test_rail_reads_the_train_pings_of_the_day_before_its_own_and_the_next(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    put_service_dates([(DAY, VERSION)])
    output = RecordingOutput()

    assert infer(store, work_dir, output)

    assert output.seen == [(VERSION, [(BEFORE, "801"), (DAY, "802"), (NEXT, "803")])]
    expected = f"service date {DAY}: train pings 1 on {BEFORE}, 1 on {DAY}, 1 on {NEXT}"
    assert expected in caplog.text
    assert f"GTFS version {VERSION} has 0 rail routes, 0 platforms" in caplog.text
    trips = "1 rail trips holding 1 train pings, 2 pings in trips of other service dates"
    assert trips in caplog.text
    assert f"service date {DAY}: 0 station arrivals, 0 timed" in caplog.text
    assert f"service date {DAY}: 0 of 0 timed rail arrivals have a headway" in caplog.text


@pytest.mark.usefixtures("three_dates")
def test_a_service_date_no_gtfs_version_covers_is_still_gathered_without_one(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    put_service_dates([(NEXT, VERSION)])
    output = RecordingOutput()

    assert infer(store, work_dir, output)

    assert [version for version, _ in output.seen] == [None]
    assert f"service date {DAY} has no GTFS version" in caplog.text


@pytest.mark.parametrize(
    "key",
    [
        f"compacted/train_positions/{BEFORE}.parquet",
        f"compacted/train_positions/{DAY}.parquet",
        f"compacted/train_positions/{NEXT}.parquet",
        f"compacted/gtfsrt_vehicle_positions/{NEXT}.parquet",
    ],
)
@pytest.mark.usefixtures("three_dates")
def test_a_missing_input_file_fails_rail_naming_it(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
    key: str,
) -> None:
    put_service_dates([(DAY, VERSION)])
    store.delete(key)
    output = RecordingOutput()

    assert not infer(store, work_dir, output)

    assert output.seen == []
    expected = f"could not gather rail inputs for service date {DAY}: {key} is not in storage"
    assert expected in caplog.text


@pytest.mark.usefixtures("three_dates")
@pytest.mark.usefixtures("three_dates")
def test_rail_without_any_vehicle_positions_file_is_inferred_unmatched(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    put_service_dates([(DAY, VERSION)])
    for day in (DAY, NEXT):
        store.delete(f"compacted/gtfsrt_vehicle_positions/{day}.parquet")

    assert infer(store, work_dir, RecordingOutput())

    assert "matched to a GTFS trip from 0 vehicle position files" in caplog.text


@pytest.mark.usefixtures("three_dates")
def test_a_train_file_compacted_without_instants_fails_rail(
    store: LocalStore,
    work_dir: Path,
    put_trains: PutTrains,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    put_trains(DAY, drop=["prdt_utc"])
    put_service_dates([(DAY, VERSION)])

    assert not infer(store, work_dir, RecordingOutput())

    expected = f"compacted/train_positions/{DAY}.parquet lacks the columns prdt_utc"
    assert expected in caplog.text
