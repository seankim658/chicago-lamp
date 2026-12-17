from datetime import date
from pathlib import Path

import pytest
from lamp_publish.files import Publisher, published_files
from lamp_schemas import Mode, event_key, rail_arrival_window_key, trip_coverage_key
from lamp_storage import LocalStore

DAY = date(2026, 12, 12)


@pytest.fixture
def private(tmp_path: Path) -> LocalStore:
    store = LocalStore(tmp_path / "private")
    store.put(event_key(Mode.BUS, DAY), b"bus events")
    store.put(event_key(Mode.RAIL, DAY), b"rail events")
    store.put(trip_coverage_key(Mode.BUS, DAY), b"bus trip coverage")
    store.put(rail_arrival_window_key(DAY), b"rail windows")
    return store


@pytest.fixture
def public(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "public")


def test_a_date_publishes_its_events_and_bus_trip_coverage_unchanged(
    private: LocalStore, public: LocalStore
) -> None:
    assert Publisher(private, public).publish(DAY)

    assert public.get("bus/events/2026-12-12.parquet") == b"bus events"
    assert public.get("rail/events/2026-12-12.parquet") == b"rail events"
    assert public.get("bus/trip_coverage/2026-12-12.parquet") == b"bus trip coverage"


def test_arrival_windows_are_never_published(private: LocalStore, public: LocalStore) -> None:
    Publisher(private, public).publish(DAY)

    assert list(public.list_keys()) == [
        "bus/events/2026-12-12.parquet",
        "bus/trip_coverage/2026-12-12.parquet",
        "rail/events/2026-12-12.parquet",
    ]


def test_a_missing_file_fails_the_date_but_the_others_are_published(
    private: LocalStore, public: LocalStore, caplog: pytest.LogCaptureFixture
) -> None:
    private.delete(event_key(Mode.RAIL, DAY))

    assert not Publisher(private, public).publish(DAY)

    assert "events/rail/2026-12-12.parquet is not in the private bucket" in caplog.text
    assert public.exists("bus/events/2026-12-12.parquet")
    assert public.exists("bus/trip_coverage/2026-12-12.parquet")


def test_a_missing_file_leaves_its_earlier_copy_in_place(
    private: LocalStore, public: LocalStore
) -> None:
    public.put("rail/events/2026-12-12.parquet", b"earlier rail events")
    private.delete(event_key(Mode.RAIL, DAY))

    Publisher(private, public).publish(DAY)

    assert public.get("rail/events/2026-12-12.parquet") == b"earlier rail events"


def test_publishing_again_replaces_a_file_with_the_newer_one(
    private: LocalStore, public: LocalStore
) -> None:
    Publisher(private, public).publish(DAY)
    private.put(event_key(Mode.BUS, DAY), b"bus events, inferred again")

    Publisher(private, public).publish(DAY)

    assert public.get("bus/events/2026-12-12.parquet") == b"bus events, inferred again"


def test_every_published_key_is_at_the_bucket_root_by_mode() -> None:
    assert [file.target for file in published_files(DAY)] == [
        "bus/events/2026-12-12.parquet",
        "rail/events/2026-12-12.parquet",
        "bus/trip_coverage/2026-12-12.parquet",
    ]
