import os
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from lamp_publish.coverage import CoverageReader
from lamp_publish.files import FileKind
from lamp_publish.rebuild import ManifestRebuilder
from lamp_schemas import Feed, Mode, coverage_key
from lamp_storage import LocalStore

ParquetMaker = Callable[[Sequence[str | None]], bytes]

DAY = date(2026, 12, 12)
WRITTEN = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
PUBLISHED = (
    "bus/events/2026-12-12.parquet",
    "bus/trip_coverage/2026-12-12.parquet",
    "rail/events/2026-12-12.parquet",
    "rail/trip_coverage/2026-12-12.parquet",
)


@pytest.fixture
def private(tmp_path: Path, empty_coverage_log: bytes) -> LocalStore:
    """The coverage logs of every collection date the date's service hours fall in."""
    store = LocalStore(tmp_path / "private")
    store.put(coverage_key(DAY), empty_coverage_log)
    store.put(coverage_key(date(2026, 12, 13)), empty_coverage_log)
    return store


@pytest.fixture
def public(tmp_path: Path, parquet_file: ParquetMaker) -> LocalStore:
    """The date's published files, each last written at WRITTEN, beside the manifest and notice."""
    store = LocalStore(tmp_path / "public")
    for key in PUBLISHED:
        store.put(key, parquet_file(["0.0.0", "0.0.0"]))
        os.utime(tmp_path / "public" / key, (WRITTEN.timestamp(), WRITTEN.timestamp()))
    store.put("index.json", b"{damaged")
    store.put("NOTICE.txt", b"notice")
    return store


def rebuilder(private: LocalStore, public: LocalStore) -> ManifestRebuilder:
    return ManifestRebuilder(public, CoverageReader(private))


def test_a_rebuild_lists_every_published_file_as_the_bucket_holds_it(
    private: LocalStore, public: LocalStore
) -> None:
    rebuilt = rebuilder(private, public).rebuild(NOW)

    assert rebuilt.complete
    assert rebuilt.manifest.generated_at == NOW
    assert [entry.path for entry in rebuilt.manifest.files] == list(PUBLISHED)
    bus_events = rebuilt.manifest.files[0]
    assert bus_events.kind == FileKind.EVENTS
    assert bus_events.mode == Mode.BUS
    assert bus_events.service_date == DAY
    assert bus_events.rows == 2
    assert bus_events.size_bytes == len(public.get(PUBLISHED[0]))
    assert bus_events.pipeline_version == "0.0.0"
    assert bus_events.written_at == WRITTEN


def test_a_rebuild_works_out_each_event_files_coverage_again(
    private: LocalStore, public: LocalStore
) -> None:
    files = rebuilder(private, public).rebuild(NOW).manifest.files

    bus_events, bus_trips, rail_events, rail_trips = files
    assert bus_events.coverage is not None
    assert [feed.feed for feed in bus_events.coverage] == [
        Feed.BUS_VEHICLES,
        Feed.GTFSRT_VEHICLE_POSITIONS,
    ]
    assert bus_events.coverage[0].scheduled_polls == 2880
    assert bus_events.coverage[0].successful_polls == 0
    assert rail_events.coverage is not None
    assert bus_trips.coverage is None
    assert rail_trips.coverage is None


def test_a_key_that_is_not_a_published_file_is_left_out_and_named(
    private: LocalStore, public: LocalStore, caplog: pytest.LogCaptureFixture
) -> None:
    public.put("bus/events/notes.txt", b"stray")

    rebuilt = rebuilder(private, public).rebuild(NOW)

    assert rebuilt.complete
    assert [entry.path for entry in rebuilt.manifest.files] == list(PUBLISHED)
    assert "left bus/events/notes.txt out of the manifest" in caplog.text
    assert "index.json" not in caplog.text
    assert "NOTICE.txt" not in caplog.text


def test_a_file_that_cannot_be_read_is_left_out_and_the_rebuild_is_incomplete(
    private: LocalStore, public: LocalStore, caplog: pytest.LogCaptureFixture
) -> None:
    public.put("rail/events/2026-12-12.parquet", b"not parquet")

    rebuilt = rebuilder(private, public).rebuild(NOW)

    assert not rebuilt.complete
    assert "rail/events/2026-12-12.parquet" not in [entry.path for entry in rebuilt.manifest.files]
    assert len(rebuilt.manifest.files) == len(PUBLISHED) - 1
    assert "left rail/events/2026-12-12.parquet out of the manifest, since it can't be" in (
        caplog.text
    )


def test_an_event_file_whose_coverage_cannot_be_worked_out_is_listed_without_it(
    private: LocalStore, public: LocalStore
) -> None:
    # Bus hours of the date run into the next collection date.
    private.delete(coverage_key(date(2026, 12, 13)))

    rebuilt = rebuilder(private, public).rebuild(NOW)

    assert not rebuilt.complete
    bus_events, _, rail_events, _ = rebuilt.manifest.files
    assert bus_events.coverage is None
    assert rail_events.coverage is not None
