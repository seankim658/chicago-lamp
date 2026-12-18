import json
from datetime import UTC, date, datetime

import pytest
from lamp_publish.coverage import FeedCoverage
from lamp_publish.files import FileKind, PublicFile, PublishedFile
from lamp_publish.manifest import (
    DICTIONARY_URL,
    MANIFEST_VERSION,
    NOTICE,
    FeedCoverageEntry,
    FileEntry,
    InvalidManifestError,
    Manifest,
    decode,
    encode,
    file_entry,
)
from lamp_publish.stats import FileStats
from lamp_schemas import Feed, Mode

DAY = date(2026, 12, 12)
WRITTEN = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)


def bus_events(day: date = DAY, rows: int = 100) -> FileEntry:
    coverage = (
        FeedCoverageEntry(Feed.BUS_VEHICLES, 2880, 2875, 99.83),
        FeedCoverageEntry(Feed.GTFSRT_VEHICLE_POSITIONS, 1440, 1440, 100.0),
    )
    path = f"bus/events/{day}.parquet"
    return FileEntry(path, FileKind.EVENTS, Mode.BUS, day, rows, 5000, "0.0.0", WRITTEN, coverage)


def trip_coverage(day: date = DAY) -> FileEntry:
    path = f"bus/trip_coverage/{day}.parquet"
    return FileEntry(path, FileKind.TRIP_COVERAGE, Mode.BUS, day, 10, 800, "0.0.0", WRITTEN, None)


def test_a_manifest_reads_back_as_it_was_written() -> None:
    manifest = Manifest(NOW, (bus_events(), trip_coverage()))

    assert decode(encode(manifest)) == manifest


def test_a_written_manifest_carries_its_version_notice_and_dictionary_link() -> None:
    written = json.loads(encode(Manifest(NOW, (bus_events(),))))

    assert written["manifest_version"] == MANIFEST_VERSION
    assert written["generated_at"] == "2026-12-15T10:00:00Z"
    assert written["notice"] == NOTICE
    assert written["dictionary"] == DICTIONARY_URL
    assert written["files"][0] == {
        "path": "bus/events/2026-12-12.parquet",
        "kind": "events",
        "mode": "bus",
        "service_date": "2026-12-12",
        "rows": 100,
        "size_bytes": 5000,
        "pipeline_version": "0.0.0",
        "written_at": "2026-12-14T10:00:00Z",
        "coverage": [
            {
                "feed": "bus_vehicles",
                "scheduled_polls": 2880,
                "successful_polls": 2875,
                "percent": 99.83,
            },
            {
                "feed": "gtfsrt_vehicle_positions",
                "scheduled_polls": 1440,
                "successful_polls": 1440,
                "percent": 100.0,
            },
        ],
    }


def test_the_notice_names_cta_its_license_and_no_endorsement() -> None:
    assert "provided by the Chicago Transit Authority" in NOTICE
    assert "Developer License Agreement" in NOTICE
    assert "not affiliated with or endorsed by CTA" in NOTICE


def test_new_entries_replace_those_with_the_same_path_and_keep_the_rest() -> None:
    older = Manifest(WRITTEN, (bus_events(rows=1), trip_coverage()))
    newer_day = date(2026, 12, 13)

    updated = older.with_files((bus_events(newer_day), bus_events(rows=2)), NOW)

    assert updated.generated_at == NOW
    assert [(entry.path, entry.rows) for entry in updated.files] == [
        ("bus/events/2026-12-12.parquet", 2),
        ("bus/trip_coverage/2026-12-12.parquet", 10),
        ("bus/events/2026-12-13.parquet", 100),
    ]


def test_another_manifest_version_is_refused() -> None:
    written = json.loads(encode(Manifest(NOW, ())))
    written["manifest_version"] = 2

    with pytest.raises(InvalidManifestError, match="manifest_version must be 1, got 2"):
        decode(json.dumps(written).encode())


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"path": "bus/events/other.parquet"}, "path must be 'bus/events/2026-12-12.parquet'"),
        ({"rows": "100"}, "rows"),
        ({"rows": -1}, "must not be negative"),
        ({"written_at": "2026-12-14T10:00:00"}, "written_at"),
        ({"kind": "windows"}, "kind"),
    ],
)
def test_a_damaged_file_entry_is_refused(change: dict[str, object], message: str) -> None:
    written = json.loads(encode(Manifest(NOW, (bus_events(),))))
    written["files"][0].update(change)

    with pytest.raises(InvalidManifestError, match=message):
        decode(json.dumps(written).encode())


def test_coverage_that_does_not_add_up_is_refused() -> None:
    written = json.loads(encode(Manifest(NOW, (bus_events(),))))
    written["files"][0]["coverage"][0]["percent"] = 50.0

    with pytest.raises(InvalidManifestError, match=r"percent must be 99\.83"):
        decode(json.dumps(written).encode())


def test_a_trip_coverage_file_with_feed_coverage_is_refused() -> None:
    with pytest.raises(ValueError, match="a trip coverage file has no feed coverage"):
        FileEntry(
            "bus/trip_coverage/2026-12-12.parquet",
            FileKind.TRIP_COVERAGE,
            Mode.BUS,
            DAY,
            10,
            800,
            "0.0.0",
            WRITTEN,
            (FeedCoverageEntry(Feed.BUS_VEHICLES, 1, 1, 100.0),),
        )


def test_an_event_file_may_have_no_coverage() -> None:
    entry = FileEntry(
        "rail/events/2026-12-12.parquet",
        FileKind.EVENTS,
        Mode.RAIL,
        DAY,
        0,
        400,
        None,
        WRITTEN,
        None,
    )

    assert decode(encode(Manifest(NOW, (entry,)))).files == (entry,)


def test_text_that_is_not_json_is_refused() -> None:
    with pytest.raises(InvalidManifestError, match="the manifest is not valid"):
        decode(b"{not json")


def test_a_copied_file_gives_its_entry_with_each_feeds_percent_to_two_places() -> None:
    copied = PublicFile(
        PublishedFile(FileKind.EVENTS, Mode.RAIL, DAY), 400, FileStats(7, "0.0.0"), WRITTEN
    )
    coverage = [FeedCoverage(Feed.TRAIN_POSITIONS, 2880, 2879)]

    entry = file_entry(copied, coverage)

    assert entry == FileEntry(
        "rail/events/2026-12-12.parquet",
        FileKind.EVENTS,
        Mode.RAIL,
        DAY,
        7,
        400,
        "0.0.0",
        WRITTEN,
        (FeedCoverageEntry(Feed.TRAIN_POSITIONS, 2880, 2879, 99.97),),
    )
