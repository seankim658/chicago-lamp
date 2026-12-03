import io
import zipfile
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest
from lamp_gtfs.archive import GtfsArchive
from lamp_gtfs.feed import REQUIRED_FILES
from lamp_gtfs.service_dates import (
    MAX_SERVICE_DAYS,
    InvalidCalendarError,
    MissingTablesError,
    ServiceDateMap,
)
from lamp_gtfs.tables import TableWriter
from lamp_schemas import SERVICE_DATES_KEY
from lamp_storage import LocalStore

CALENDAR_HEADER = (
    "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date"
)
EVERY_DAY = "1,1,1,1,1,1,1"
WEEKDAYS = "1,1,1,1,1,0,0"
CALENDAR_DATES_HEADER = "service_id,date,exception_type"


def calendar(*rows: str) -> str:
    return "\n".join([CALENDAR_HEADER, *rows]) + "\n"


def calendar_dates(*rows: str) -> str:
    return "\n".join([CALENDAR_DATES_HEADER, *rows]) + "\n"


def add_version(store: LocalStore, seen: list[date], **files: str) -> str:
    """Store a hand-written feed with its tables, seen on each date, and return its SHA-256."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zip_file:
        for name in REQUIRED_FILES:
            zip_file.writestr(name, "made_up_column\nmade up\n")
        for name, text in files.items():
            zip_file.writestr(f"{name}.txt", text)
    data = buffer.getvalue()
    archive = GtfsArchive(store)
    sha256 = archive.add(data, seen[0]).sha256
    for day in seen[1:]:
        archive.record_sighting(sha256, day)
    TableWriter(store).ensure(sha256, data)
    return sha256


def read_map(store: LocalStore, tmp_path: Path) -> dict[date, str]:
    path = tmp_path / "map.parquet"
    path.write_bytes(store.get(SERVICE_DATES_KEY))
    rows = duckdb.execute(
        "SELECT service_date, static_version FROM read_parquet(?)", [str(path)]
    ).fetchall()
    return dict(rows)


def read_services(store: LocalStore, tmp_path: Path) -> dict[date, list[str]]:
    path = tmp_path / "map.parquet"
    path.write_bytes(store.get(SERVICE_DATES_KEY))
    rows = duckdb.execute(
        "SELECT service_date, service_ids FROM read_parquet(?)", [str(path)]
    ).fetchall()
    return dict(rows)


def days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "bucket")


def test_a_weekday_service_maps_only_weekdays(store: LocalStore, tmp_path: Path) -> None:
    # 2026-11-30 is a Monday.
    sha256 = add_version(
        store, [date(2026, 11, 30)], calendar=calendar(f"wk,{WEEKDAYS},20261130,20261206")
    )

    assert ServiceDateMap(store).write() == 5

    assert read_map(store, tmp_path) == dict.fromkeys(
        days(date(2026, 11, 30), date(2026, 12, 4)), sha256
    )


def test_calendar_dates_add_and_remove_single_days(store: LocalStore, tmp_path: Path) -> None:
    add_version(
        store,
        [date(2026, 11, 30)],
        calendar=calendar(f"wk,{WEEKDAYS},20261130,20261206"),
        calendar_dates=calendar_dates("wk,20261201,2", "wk,20261205,1", "other,20261213,1"),
    )

    ServiceDateMap(store).write()

    assert sorted(read_map(store, tmp_path)) == [
        date(2026, 11, 30),
        date(2026, 12, 2),
        date(2026, 12, 3),
        date(2026, 12, 4),
        date(2026, 12, 5),
        date(2026, 12, 13),
    ]


def test_each_date_lists_the_services_running_on_it_in_order(
    store: LocalStore, tmp_path: Path
) -> None:
    # 2026-11-30 is a Monday, and 2026-12-05 a Saturday.
    add_version(
        store,
        [date(2026, 11, 30)],
        calendar=calendar(
            f"wk,{WEEKDAYS},20261130,20261206",
            "sat,0,0,0,0,0,1,0,20261130,20261206",
            f"all,{EVERY_DAY},20261130,20261206",
        ),
        calendar_dates=calendar_dates("wk,20261201,2", "holiday,20261201,1"),
    )

    ServiceDateMap(store).write()

    services = read_services(store, tmp_path)
    assert services[date(2026, 11, 30)] == ["all", "wk"]
    assert services[date(2026, 12, 1)] == ["all", "holiday"]
    assert services[date(2026, 12, 5)] == ["all", "sat"]


def test_a_date_lists_only_the_services_of_the_version_it_uses(
    store: LocalStore, tmp_path: Path
) -> None:
    add_version(store, [date(2026, 11, 1)], calendar=calendar(f"a,{EVERY_DAY},20261101,20261231"))
    add_version(store, [date(2026, 11, 20)], calendar=calendar(f"b,{EVERY_DAY},20261101,20261231"))

    ServiceDateMap(store).write()

    services = read_services(store, tmp_path)
    assert services[date(2026, 11, 19)] == ["a"]
    assert services[date(2026, 11, 20)] == ["b"]


def test_a_version_with_only_calendar_dates_is_mapped(store: LocalStore, tmp_path: Path) -> None:
    sha256 = add_version(
        store, [date(2026, 11, 30)], calendar_dates=calendar_dates("one,20261225,1")
    )

    ServiceDateMap(store).write()

    assert read_map(store, tmp_path) == {date(2026, 12, 25): sha256}


def test_a_version_first_seen_later_takes_over_from_that_date(
    store: LocalStore, tmp_path: Path
) -> None:
    old = add_version(
        store, [date(2026, 11, 1)], calendar=calendar(f"a,{EVERY_DAY},20261101,20261231")
    )
    new = add_version(
        store, [date(2026, 11, 20)], calendar=calendar(f"b,{EVERY_DAY},20261101,20261231")
    )

    ServiceDateMap(store).write()

    mapped = read_map(store, tmp_path)
    assert mapped[date(2026, 11, 19)] == old
    assert mapped[date(2026, 11, 20)] == new
    assert mapped[date(2026, 12, 31)] == new


def test_a_version_posted_before_it_takes_effect_waits_for_its_service(
    store: LocalStore, tmp_path: Path
) -> None:
    old = add_version(
        store, [date(2026, 11, 1)], calendar=calendar(f"a,{EVERY_DAY},20261101,20261231")
    )
    new = add_version(
        store, [date(2026, 11, 20)], calendar=calendar(f"b,{EVERY_DAY},20261201,20261231")
    )

    ServiceDateMap(store).write()

    mapped = read_map(store, tmp_path)
    assert mapped[date(2026, 11, 25)] == old
    assert mapped[date(2026, 12, 1)] == new


def test_a_date_before_every_sighting_uses_the_earliest_seen_version(
    store: LocalStore, tmp_path: Path
) -> None:
    first = add_version(
        store, [date(2026, 11, 15)], calendar=calendar(f"a,{EVERY_DAY},20261101,20261231")
    )
    add_version(store, [date(2026, 11, 20)], calendar=calendar(f"b,{EVERY_DAY},20261101,20261231"))

    ServiceDateMap(store).write()

    assert read_map(store, tmp_path)[date(2026, 11, 1)] == first


def test_versions_first_seen_on_one_day_go_to_the_one_seen_until_later(
    store: LocalStore, tmp_path: Path
) -> None:
    add_version(store, [date(2026, 11, 20)], calendar=calendar(f"a,{EVERY_DAY},20261101,20261231"))
    longer = add_version(
        store,
        [date(2026, 11, 20), date(2026, 11, 21)],
        calendar=calendar(f"b,{EVERY_DAY},20261101,20261231"),
    )

    ServiceDateMap(store).write()

    assert read_map(store, tmp_path)[date(2026, 11, 25)] == longer


def test_a_sighted_version_without_tables_fails_and_keeps_the_earlier_map(
    store: LocalStore,
) -> None:
    add_version(store, [date(2026, 11, 1)], calendar=calendar(f"a,{EVERY_DAY},20261101,20261130"))
    ServiceDateMap(store).write()
    before = store.get(SERVICE_DATES_KEY)
    GtfsArchive(store).record_sighting("f" * 64, date(2026, 11, 2))

    with pytest.raises(MissingTablesError, match="tables command"):
        ServiceDateMap(store).write()

    assert store.get(SERVICE_DATES_KEY) == before


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (f"a,{EVERY_DAY},2026-11-01,20261130", "a"),
        (f"a,{EVERY_DAY},20261130,20261101", "run forwards"),
        (f"a,{EVERY_DAY},20261101,20991231", f"under {MAX_SERVICE_DAYS} days"),
    ],
    ids=["a date that isn't YYYYMMDD", "an end before its start", "a span far too long"],
)
def test_a_calendar_that_cant_give_dates_fails(store: LocalStore, row: str, message: str) -> None:
    add_version(store, [date(2026, 11, 1)], calendar=calendar(row))

    with pytest.raises(InvalidCalendarError, match=message):
        ServiceDateMap(store).write()

    assert not store.exists(SERVICE_DATES_KEY)


def test_a_calendar_without_a_weekday_column_fails(store: LocalStore) -> None:
    add_version(
        store,
        [date(2026, 11, 1)],
        calendar="service_id,monday,start_date,end_date\na,1,20261101,20261130\n",
    )

    with pytest.raises(InvalidCalendarError, match="tuesday"):
        ServiceDateMap(store).write()
