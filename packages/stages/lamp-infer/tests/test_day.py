import logging
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from lamp_infer.bus_day import BusGathering, GatheredBusDay
from lamp_infer.day import DayInference, ModeWork, WorkArea, Workspace, Written
from lamp_infer.inputs import MissingInputError
from lamp_infer.tables import BUS_TRIP_PINGS
from lamp_storage import LocalStore, StorageError

DAY = date(2026, 11, 27)
NEXT = date(2026, 11, 28)
VERSION = "ddbf306e" + "0" * 56

PutPings = Callable[..., None]
PutServiceDates = Callable[[Sequence[tuple[date, str]]], None]


def ping(vid: str, instant: datetime, pdist: int) -> dict[str, object]:
    """A ping of a trip that started on DAY."""
    trip = {"tatripid": "T1", "stsd": DAY.isoformat(), "pid": 501}
    return {"vid": vid, "tmstmp_utc": instant, "poll_time_utc": instant, "pdist": pdist, **trip}


class RecordingOutput:
    """An output that notes what it was given to read, and can be made to fail."""

    def __init__(self, fail: bool = False) -> None:
        self.seen: list[tuple[str | None, list[tuple[str, datetime]]]] = []
        self._fail = fail

    @property
    def name(self) -> str:
        return "recording"

    def write(self, gathered: GatheredBusDay) -> Written:
        if self._fail:
            raise StorageError("the bucket is unreachable")
        # The view name is a constant, so nothing is injected.
        pings = gathered.connection.execute(
            f"SELECT vid, tmstmp_utc FROM {BUS_TRIP_PINGS} ORDER BY tmstmp_utc"  # noqa: S608
        ).fetchall()
        self.seen.append((gathered.static_version, pings))
        return Written("events/bus/recorded.parquet", len(pings))


@pytest.fixture
def both_dates(put_pings: PutPings, put_positions: PutPings) -> None:
    for day in (DAY, NEXT):
        put_pings(day)
        put_positions(day)


def test_outputs_read_the_trips_of_the_date_and_the_next_one_with_its_gtfs_version(
    store: LocalStore,
    work_dir: Path,
    put_pings: PutPings,
    put_positions: PutPings,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    evening = datetime(2026, 11, 28, 5, tzinfo=UTC)
    after_midnight = datetime(2026, 11, 28, 6, 10, tzinfo=UTC)
    behind = datetime(2026, 11, 28, 6, 11, tzinfo=UTC)
    put_pings(DAY, ping("1", evening, 100), {"vid": "9", "tmstmp_utc": evening})
    put_pings(NEXT, ping("1", after_midnight, 900), ping("1", behind, 800))
    put_positions(DAY)
    put_positions(NEXT)
    put_service_dates([(DAY, VERSION), (NEXT, "f" * 64)])
    output = RecordingOutput()

    assert DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), [output])]).infer(DAY)

    assert output.seen == [(VERSION, [("1", evening), ("1", after_midnight)])]
    expected = "2 bus pings in trips, 1 behind where their trip had reached, 1 with no trip"
    assert expected in caplog.text
    assert "0 bus departures, 0 with a headway" in caplog.text


@pytest.mark.usefixtures("both_dates")
def test_a_service_date_no_gtfs_version_covers_is_still_inferred_without_one(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    put_service_dates([(NEXT, VERSION)])
    output = RecordingOutput()

    assert DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), [output])]).infer(DAY)

    assert output.seen == [(None, [])]
    assert f"service date {DAY} has no GTFS version" in caplog.text


@pytest.mark.parametrize(
    "key",
    [
        "compacted/bus_vehicles/2026-11-27.parquet",
        "compacted/bus_vehicles/2026-11-28.parquet",
        "compacted/gtfsrt_vehicle_positions/2026-11-28.parquet",
        "gtfs/service_dates.parquet",
    ],
)
@pytest.mark.usefixtures("both_dates")
def test_a_missing_input_fails_the_date_naming_its_file(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
    key: str,
) -> None:
    put_service_dates([(DAY, VERSION)])
    store.delete(key)
    output = RecordingOutput()

    assert not DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), [output])]).infer(
        DAY
    )

    assert output.seen == []
    assert (
        f"could not gather bus inputs for service date {DAY}: {key} is not in storage"
        in caplog.text
    )


@pytest.mark.parametrize(
    ("deleted", "files"),
    [
        (["compacted/gtfsrt_vehicle_positions/2026-11-27.parquet"], 1),
        (
            [
                "compacted/gtfsrt_vehicle_positions/2026-11-27.parquet",
                "compacted/gtfsrt_vehicle_positions/2026-11-28.parquet",
            ],
            0,
        ),
    ],
    ids=["collected before the first positions file", "no positions file at all"],
)
@pytest.mark.usefixtures("both_dates")
def test_a_date_before_the_first_vehicle_positions_file_is_inferred_unmatched(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
    deleted: list[str],
    files: int,
) -> None:
    caplog.set_level(logging.INFO)
    put_service_dates([(DAY, VERSION)])
    for key in deleted:
        store.delete(key)

    assert DayInference(
        Workspace(work_dir), [ModeWork(BusGathering(store), [RecordingOutput()])]
    ).infer(DAY)

    assert f"matched to a GTFS trip from {files} vehicle position files" in caplog.text


@pytest.mark.usefixtures("both_dates")
def test_a_ping_file_compacted_before_instants_were_kept_fails_the_date(
    store: LocalStore,
    work_dir: Path,
    put_pings: PutPings,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    put_pings(NEXT, drop=["tmstmp_utc"])
    put_service_dates([(DAY, VERSION)])

    assert not DayInference(
        Workspace(work_dir), [ModeWork(BusGathering(store), [RecordingOutput()])]
    ).infer(DAY)

    expected = "compacted/bus_vehicles/2026-11-28.parquet lacks the columns tmstmp_utc"
    assert expected in caplog.text


@pytest.mark.usefixtures("both_dates")
def test_a_map_listing_the_date_twice_fails_it(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    put_service_dates([(DAY, VERSION), (DAY, "f" * 64)])

    assert not DayInference(
        Workspace(work_dir), [ModeWork(BusGathering(store), [RecordingOutput()])]
    ).infer(DAY)

    assert f"gtfs/service_dates.parquet lists {DAY} 2 times, not once" in caplog.text


@pytest.mark.usefixtures("both_dates")
def test_a_failing_output_fails_the_date_but_the_others_still_write(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    put_service_dates([(DAY, VERSION)])
    working = RecordingOutput()
    outputs = [RecordingOutput(fail=True), working]

    assert not DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), outputs)]).infer(
        DAY
    )

    assert working.seen == [(VERSION, [])]
    assert "could not write recording for service date 2026-11-27" in caplog.text


@pytest.mark.usefixtures("both_dates")
def test_the_work_folder_is_left_empty(
    store: LocalStore, work_dir: Path, put_service_dates: PutServiceDates
) -> None:
    put_service_dates([(DAY, VERSION)])

    DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), [RecordingOutput()])]).infer(
        DAY
    )

    assert list(work_dir.iterdir()) == []


@pytest.mark.usefixtures("both_dates")
def test_a_missing_gtfs_table_fails_the_date_naming_it(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    put_service_dates([(DAY, VERSION)])
    key = f"gtfs/tables/{VERSION}/trips.parquet"
    store.delete(key)
    output = RecordingOutput()

    assert not DayInference(Workspace(work_dir), [ModeWork(BusGathering(store), [output])]).infer(
        DAY
    )

    assert output.seen == []
    assert (
        f"could not gather bus inputs for service date {DAY}: {key} is not in storage"
        in caplog.text
    )


@pytest.mark.usefixtures("both_dates")
def test_the_gtfs_ids_the_version_offers_are_logged(
    store: LocalStore,
    work_dir: Path,
    put_service_dates: PutServiceDates,
    put_gtfs: Callable[..., None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    put_service_dates([(DAY, VERSION)])
    trips = [("22", "0", "North"), ("22", "1", "South"), ("22", "0", "East"), ("22", "1", "East")]
    put_gtfs(VERSION, routes=[("22", "3")], stops=[("1001",)], trips=trips)

    assert DayInference(
        Workspace(work_dir), [ModeWork(BusGathering(store), [RecordingOutput()])]
    ).infer(DAY)

    expected = (
        f"GTFS version {VERSION} has 1 bus routes, 1 stops and 2 bus route directions, "
        "and 1 route directions with no single direction_id"
    )
    assert expected in caplog.text


class TableGathering:
    """A mode that builds one table, or fails to gather when told to."""

    def __init__(self, mode: str, fail: bool = False) -> None:
        self._mode = mode
        self._fail = fail

    @property
    def mode(self) -> str:
        return self._mode

    def gather(self, area: WorkArea) -> WorkArea:
        if self._fail:
            raise MissingInputError(f"compacted/{self._mode}.parquet is not in storage")
        area.connection.execute(f"CREATE TABLE {self._mode}_table AS SELECT 1 AS one")
        return area


class TablesOutput:
    """An output that notes which tables its mode's connection holds."""

    def __init__(self) -> None:
        self.tables: list[list[str]] = []

    @property
    def name(self) -> str:
        return "tables"

    def write(self, gathered: WorkArea) -> Written:
        rows = gathered.connection.execute("SHOW TABLES").fetchall()
        self.tables.append([table for (table,) in rows])
        return Written("tables", len(rows))


def test_a_mode_that_cannot_gather_fails_the_date_but_the_other_modes_still_write(
    work_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    output = TablesOutput()
    modes = [
        ModeWork(TableGathering("rail", fail=True), [TablesOutput()]),
        ModeWork(TableGathering("bus"), [output]),
    ]

    assert not DayInference(Workspace(work_dir), modes).infer(DAY)

    assert output.tables == [["bus_table"]]
    expected = f"could not gather rail inputs for service date {DAY}: compacted/rail.parquet"
    assert expected in caplog.text


def test_each_mode_works_apart_and_leaves_the_work_folder_empty(work_dir: Path) -> None:
    first, second = TablesOutput(), TablesOutput()
    modes = [
        ModeWork(TableGathering("rail"), [first]),
        ModeWork(TableGathering("bus"), [second]),
    ]

    assert DayInference(Workspace(work_dir), modes).infer(DAY)

    assert (first.tables, second.tables) == ([["rail_table"]], [["bus_table"]])
    assert list(work_dir.iterdir()) == []
