import io
import zipfile
from pathlib import Path

import duckdb
import pytest
from lamp_gtfs.archive import zip_key
from lamp_gtfs.tables import TABLE_NAMES, InvalidTableError, TableWriter
from lamp_schemas import gtfs_table_key
from lamp_storage import LocalStore

SHA256 = "a" * 64
# Hand-written files in GTFS's shape, holding no CTA data.
CORE = {
    "agency.txt": "agency_id,agency_name\nmade_up,Made Up Transit\n",
    "routes.txt": "route_id,route_short_name\n9,9\n",
    "stops.txt": 'stop_id,stop_code,stop_name\n00123,0042,"Halsted, North"\n',
    "trips.txt": "route_id,service_id,trip_id\n9,weekday,1001\n",
    "stop_times.txt": "trip_id,arrival_time,stop_id,stop_sequence\n1001,25:01:00,00123,1\n",
    "calendar.txt": "service_id,monday,start_date,end_date\nweekday,1,20261101,20261231\n",
}


def build_zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def read_table(
    store: LocalStore, table: str, tmp_path: Path
) -> tuple[list[str], list[tuple[object, ...]]]:
    path = tmp_path / f"{table}.parquet"
    path.write_bytes(store.get(gtfs_table_key(SHA256, table)))
    result = duckdb.execute("SELECT * FROM read_parquet(?)", [str(path)])
    names = [column[0] for column in result.description]
    return names, result.fetchall()


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "bucket")


def test_each_file_becomes_a_table_of_its_text_unchanged(store: LocalStore, tmp_path: Path) -> None:
    TableWriter(store).ensure(SHA256, build_zip(CORE))

    assert read_table(store, "stops", tmp_path) == (
        ["stop_id", "stop_code", "stop_name"],
        [("00123", "0042", "Halsted, North")],
    )
    assert read_table(store, "stop_times", tmp_path)[1] == [("1001", "25:01:00", "00123", "1")]


def test_every_column_is_text(store: LocalStore, tmp_path: Path) -> None:
    TableWriter(store).ensure(SHA256, build_zip(CORE))
    path = tmp_path / "calendar.parquet"
    path.write_bytes(store.get(gtfs_table_key(SHA256, "calendar")))

    types = duckdb.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(path)]).fetchall()

    assert {row[1] for row in types} == {"VARCHAR"}


def test_a_file_the_zip_lacks_has_no_table(store: LocalStore) -> None:
    TableWriter(store).ensure(SHA256, build_zip(CORE))

    assert not store.exists(gtfs_table_key(SHA256, "shapes"))
    assert not store.exists(gtfs_table_key(SHA256, "calendar_dates"))
    assert not store.exists(gtfs_table_key(SHA256, "agency"))


def test_an_empty_field_is_null_and_a_byte_order_mark_is_dropped(
    store: LocalStore, tmp_path: Path
) -> None:
    files = {**CORE, "routes.txt": "﻿route_id,route_color\n9,\n"}

    TableWriter(store).ensure(SHA256, build_zip(files))

    assert read_table(store, "routes", tmp_path) == (["route_id", "route_color"], [("9", None)])


def test_a_file_with_only_a_header_gives_an_empty_table(store: LocalStore, tmp_path: Path) -> None:
    files = {**CORE, "calendar_dates.txt": "service_id,date,exception_type\n"}

    TableWriter(store).ensure(SHA256, build_zip(files))

    assert read_table(store, "calendar_dates", tmp_path) == (
        ["service_id", "date", "exception_type"],
        [],
    )


@pytest.mark.parametrize(
    "stop_times",
    [
        "trip_id,stop_id\n1001,00123,extra\n",
        "trip_id,stop_id\n1001\n",
        "",
    ],
    ids=["a row too long", "a row too short", "no header"],
)
def test_a_file_that_is_not_gtfs_csv_fails_and_leaves_the_version_without_tables(
    store: LocalStore, stop_times: str
) -> None:
    writer = TableWriter(store)

    with pytest.raises(InvalidTableError, match=r"stop_times\.txt"):
        writer.ensure(SHA256, build_zip({**CORE, "stop_times.txt": stop_times}))

    assert not writer.has_tables(SHA256)


def test_trips_is_written_last() -> None:
    assert TABLE_NAMES[-1] == "trips"


def test_ensure_reads_the_stored_zip_when_not_given_one(store: LocalStore) -> None:
    store.put(zip_key(SHA256), build_zip(CORE))
    writer = TableWriter(store)

    assert writer.ensure(SHA256)

    assert writer.has_tables(SHA256)


def test_ensure_leaves_a_version_that_has_tables_alone(store: LocalStore) -> None:
    writer = TableWriter(store)
    writer.ensure(SHA256, build_zip(CORE))
    before = store.get(gtfs_table_key(SHA256, "stops"))

    assert not writer.ensure(SHA256, build_zip({**CORE, "stops.txt": "stop_id\nchanged\n"}))

    assert store.get(gtfs_table_key(SHA256, "stops")) == before
