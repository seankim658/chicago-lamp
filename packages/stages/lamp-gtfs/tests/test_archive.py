import hashlib
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from lamp_gtfs.archive import GtfsArchive, Sighting, sighting_key, zip_key
from lamp_gtfs.feed import InvalidFeedError
from lamp_storage import LocalStore

MakeFeed = Callable[..., bytes]

FIRST_DAY = date(2026, 11, 27)
NEXT_DAY = date(2026, 11, 28)


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path)


def test_a_new_zip_is_stored_under_its_hash_and_recorded_as_seen(
    store: LocalStore, make_feed: MakeFeed
) -> None:
    data = make_feed()
    sha256 = hashlib.sha256(data).hexdigest()

    added = GtfsArchive(store).add(data, FIRST_DAY)

    assert added.sha256 == sha256
    assert added.new_version
    assert store.get(f"gtfs/{sha256}.zip") == data
    assert list(store.list_keys("gtfs/seen/")) == [f"gtfs/seen/2026-11-27/{sha256}.json"]


def test_a_sighting_holds_its_date_and_hash(store: LocalStore, make_feed: MakeFeed) -> None:
    added = GtfsArchive(store).add(make_feed(), FIRST_DAY)

    sighting = json.loads(store.get(sighting_key(added.sha256, FIRST_DAY)))

    assert sighting == {"date": "2026-11-27", "sha256": added.sha256}


def test_adding_the_same_zip_twice_on_one_day_changes_nothing(
    store: LocalStore, make_feed: MakeFeed
) -> None:
    archive = GtfsArchive(store)
    archive.add(make_feed(), FIRST_DAY)
    before = sorted(store.list_keys())

    again = archive.add(make_feed(), FIRST_DAY)

    assert not again.new_version
    assert sorted(store.list_keys()) == before


def test_the_same_zip_on_a_later_day_adds_only_a_sighting(
    store: LocalStore, make_feed: MakeFeed
) -> None:
    archive = GtfsArchive(store)
    added = archive.add(make_feed(), FIRST_DAY)

    archive.add(make_feed(), NEXT_DAY)

    assert list(store.list_keys("gtfs/seen/")) == [
        sighting_key(added.sha256, FIRST_DAY),
        sighting_key(added.sha256, NEXT_DAY),
    ]


def test_a_changed_zip_is_a_new_version(store: LocalStore, make_feed: MakeFeed) -> None:
    archive = GtfsArchive(store)
    first = archive.add(make_feed(marker="one"), FIRST_DAY)

    second = archive.add(make_feed(marker="two"), FIRST_DAY)

    assert second.new_version
    assert second.sha256 != first.sha256
    assert store.exists(zip_key(first.sha256))
    assert store.exists(zip_key(second.sha256))


def test_an_invalid_zip_stores_nothing(store: LocalStore) -> None:
    with pytest.raises(InvalidFeedError):
        GtfsArchive(store).add(b"not a zip", FIRST_DAY)

    assert list(store.list_keys()) == []


def test_has_version_is_true_only_for_a_stored_zip(store: LocalStore, make_feed: MakeFeed) -> None:
    archive = GtfsArchive(store)
    added = archive.add(make_feed(), FIRST_DAY)

    assert archive.has_version(added.sha256)
    assert not archive.has_version("0" * 64)


def test_versions_lists_only_stored_zips(store: LocalStore, make_feed: MakeFeed) -> None:
    archive = GtfsArchive(store)
    first = archive.add(make_feed(marker="one"), FIRST_DAY)
    second = archive.add(make_feed(marker="two"), NEXT_DAY)
    store.put(f"gtfs/tables/{first.sha256}/trips.parquet", b"table")

    assert list(archive.versions()) == sorted([first.sha256, second.sha256])


def test_sightings_lists_each_version_on_each_date_it_was_seen(
    store: LocalStore, make_feed: MakeFeed
) -> None:
    archive = GtfsArchive(store)
    first = archive.add(make_feed(marker="one"), FIRST_DAY)
    archive.add(make_feed(marker="one"), NEXT_DAY)
    second = archive.add(make_feed(marker="two"), NEXT_DAY)

    assert sorted(archive.sightings(), key=lambda seen: (seen.seen_on, seen.sha256)) == sorted(
        [
            Sighting(first.sha256, FIRST_DAY),
            Sighting(first.sha256, NEXT_DAY),
            Sighting(second.sha256, NEXT_DAY),
        ],
        key=lambda seen: (seen.seen_on, seen.sha256),
    )
