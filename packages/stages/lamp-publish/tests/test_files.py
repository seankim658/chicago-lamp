from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from lamp_publish.files import FileKind, Publisher, parse_public_key, public_key, published_files
from lamp_publish.stats import FileStats
from lamp_schemas import Mode, event_key, rail_arrival_window_key, trip_coverage_key
from lamp_storage import LocalStore

ParquetMaker = Callable[[Sequence[str | None]], bytes]

DAY = date(2026, 12, 12)
NOW = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)


def publisher(private: LocalStore, public: LocalStore) -> Publisher:
    return Publisher(private, public, lambda: NOW)


@pytest.fixture
def private(tmp_path: Path, parquet_file: ParquetMaker) -> LocalStore:
    store = LocalStore(tmp_path / "private")
    store.put(event_key(Mode.BUS, DAY), parquet_file(["0.0.0", "0.0.0"]))
    store.put(event_key(Mode.RAIL, DAY), parquet_file(["0.0.0"]))
    store.put(trip_coverage_key(Mode.BUS, DAY), parquet_file(["0.0.0", "0.0.0", "0.0.0"]))
    store.put(trip_coverage_key(Mode.RAIL, DAY), parquet_file(["0.0.0", "0.0.0", "0.0.0", "0.0.0"]))
    store.put(rail_arrival_window_key(DAY), parquet_file(["0.0.0"]))
    return store


@pytest.fixture
def public(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "public")


def test_a_date_publishes_its_events_and_trip_coverage_unchanged(
    private: LocalStore, public: LocalStore
) -> None:
    assert publisher(private, public).publish(DAY).complete

    for file in published_files(DAY):
        assert public.get(file.target) == private.get(file.source)


def test_each_copied_file_reports_its_size_stats_and_when_it_was_written(
    private: LocalStore, public: LocalStore
) -> None:
    published = publisher(private, public).publish(DAY)

    assert {copied.written_at for copied in published.copied} == {NOW}
    described = {copied.file.target: (copied.size, copied.stats) for copied in published.copied}
    assert described == {
        "bus/events/2026-12-12.parquet": (
            len(private.get(event_key(Mode.BUS, DAY))),
            FileStats(2, "0.0.0"),
        ),
        "rail/events/2026-12-12.parquet": (
            len(private.get(event_key(Mode.RAIL, DAY))),
            FileStats(1, "0.0.0"),
        ),
        "bus/trip_coverage/2026-12-12.parquet": (
            len(private.get(trip_coverage_key(Mode.BUS, DAY))),
            FileStats(3, "0.0.0"),
        ),
        "rail/trip_coverage/2026-12-12.parquet": (
            len(private.get(trip_coverage_key(Mode.RAIL, DAY))),
            FileStats(4, "0.0.0"),
        ),
    }


def test_arrival_windows_are_never_published(private: LocalStore, public: LocalStore) -> None:
    publisher(private, public).publish(DAY)

    assert list(public.list_keys()) == [
        "bus/events/2026-12-12.parquet",
        "bus/trip_coverage/2026-12-12.parquet",
        "rail/events/2026-12-12.parquet",
        "rail/trip_coverage/2026-12-12.parquet",
    ]


def test_a_missing_file_fails_the_date_but_the_others_are_published(
    private: LocalStore, public: LocalStore, caplog: pytest.LogCaptureFixture
) -> None:
    private.delete(event_key(Mode.RAIL, DAY))

    published = publisher(private, public).publish(DAY)

    assert not published.complete
    assert [copied.file.target for copied in published.copied] == [
        "bus/events/2026-12-12.parquet",
        "bus/trip_coverage/2026-12-12.parquet",
        "rail/trip_coverage/2026-12-12.parquet",
    ]
    assert "events/rail/2026-12-12.parquet is not in the private bucket" in caplog.text
    assert public.exists("bus/events/2026-12-12.parquet")
    assert public.exists("bus/trip_coverage/2026-12-12.parquet")


def test_a_missing_file_leaves_its_earlier_copy_in_place(
    private: LocalStore, public: LocalStore
) -> None:
    public.put("rail/events/2026-12-12.parquet", b"earlier rail events")
    private.delete(event_key(Mode.RAIL, DAY))

    publisher(private, public).publish(DAY)

    assert public.get("rail/events/2026-12-12.parquet") == b"earlier rail events"


def test_a_file_that_cannot_be_read_is_not_published_and_leaves_its_earlier_copy(
    private: LocalStore, public: LocalStore, caplog: pytest.LogCaptureFixture
) -> None:
    public.put("rail/events/2026-12-12.parquet", b"earlier rail events")
    private.put(event_key(Mode.RAIL, DAY), b"not parquet")

    published = publisher(private, public).publish(DAY)

    assert not published.complete
    assert public.get("rail/events/2026-12-12.parquet") == b"earlier rail events"
    assert (
        "did not publish events/rail/2026-12-12.parquet, since it can't be read as Parquet"
        in caplog.text
    )


def test_publishing_again_replaces_a_file_with_the_newer_one(
    private: LocalStore, public: LocalStore, parquet_file: ParquetMaker
) -> None:
    publisher(private, public).publish(DAY)
    newer = parquet_file(["0.0.1"])
    private.put(event_key(Mode.BUS, DAY), newer)

    publisher(private, public).publish(DAY)

    assert public.get("bus/events/2026-12-12.parquet") == newer


def test_every_published_key_is_at_the_bucket_root_by_mode() -> None:
    assert [file.target for file in published_files(DAY)] == [
        "bus/events/2026-12-12.parquet",
        "rail/events/2026-12-12.parquet",
        "bus/trip_coverage/2026-12-12.parquet",
        "rail/trip_coverage/2026-12-12.parquet",
    ]


def test_each_file_is_read_from_its_private_key() -> None:
    assert [file.source for file in published_files(DAY)] == [
        "events/bus/2026-12-12.parquet",
        "events/rail/2026-12-12.parquet",
        "trip_coverage/bus/2026-12-12.parquet",
        "trip_coverage/rail/2026-12-12.parquet",
    ]


def test_a_trip_coverage_file_is_published_beside_its_modes_events() -> None:
    assert public_key(FileKind.TRIP_COVERAGE, Mode.RAIL, DAY) == (
        "rail/trip_coverage/2026-12-12.parquet"
    )


@pytest.mark.parametrize(
    "key",
    [
        "bus/events/2026-12-12.parquet",
        "rail/events/2026-12-12.parquet",
        "bus/trip_coverage/2026-12-12.parquet",
        "rail/trip_coverage/2026-12-12.parquet",
    ],
)
def test_a_published_key_names_its_file(key: str) -> None:
    file = parse_public_key(key)

    assert file is not None
    assert file.target == key


@pytest.mark.parametrize(
    "key",
    [
        "index.json",
        "NOTICE.txt",
        "tram/events/2026-12-12.parquet",
        "bus/windows/2026-12-12.parquet",
        "bus/events/2026-02-30.parquet",
        "bus/events/2026-12-12.parquet.bak",
        "copy/bus/events/2026-12-12.parquet",
    ],
)
def test_any_other_key_names_no_published_file(key: str) -> None:
    assert parse_public_key(key) is None
