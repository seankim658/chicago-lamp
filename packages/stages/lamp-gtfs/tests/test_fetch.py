from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
from lamp_gtfs.archive import sighting_key, zip_key
from lamp_gtfs.download import Downloader, DownloadError
from lamp_gtfs.feed import InvalidFeedError
from lamp_gtfs.fetch import Fetcher, chicago_date
from lamp_gtfs.state import STATE_FILE_NAME, StateFile
from lamp_schemas import SERVICE_DATES_KEY, gtfs_table_key
from lamp_storage import LocalStore

MakeFeed = Callable[..., bytes]

ETAG = '"030b26e4071dd1:0"'
# 03:00 UTC on 28 November is still 27 November in Chicago.
NOW = datetime(2026, 11, 28, 3, 0, tzinfo=UTC)
LATER = datetime(2026, 11, 28, 21, 0, tzinfo=UTC)


class FakeCta:
    """Serves one zip, and answers 304 when asked with its ETag."""

    def __init__(self, data: bytes, etag: str | None = ETAG) -> None:
        self.data = data
        self.etag = etag
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.etag is not None and request.headers.get("If-None-Match") == self.etag:
            return httpx.Response(304)
        headers = {} if self.etag is None else {"ETag": self.etag}
        return httpx.Response(200, content=self.data, headers=headers)


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path / "bucket")


@pytest.fixture
def state_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "state"
    folder.mkdir()
    return folder


def fetcher(cta: FakeCta, store: LocalStore, state_dir: Path) -> Fetcher:
    client = httpx.Client(transport=httpx.MockTransport(cta.handle))
    downloader = Downloader(client, "https://cta.example/gtfs.zip")
    return Fetcher(downloader, store, StateFile(state_dir))


def test_sighting_dates_are_chicago_dates() -> None:
    assert chicago_date(NOW) == date(2026, 11, 27)


def test_a_first_fetch_stores_the_zip_and_records_it_as_seen(
    store: LocalStore, state_dir: Path, make_feed: MakeFeed
) -> None:
    report = fetcher(FakeCta(make_feed()), store, state_dir).run(NOW)

    assert report.new_version
    assert store.exists(zip_key(report.sha256))
    assert store.exists(sighting_key(report.sha256, date(2026, 11, 27)))
    assert StateFile(state_dir).load() is not None


def test_a_new_zip_gets_its_tables(store: LocalStore, state_dir: Path, make_feed: MakeFeed) -> None:
    report = fetcher(FakeCta(make_feed()), store, state_dir).run(NOW)

    assert report.wrote_tables
    assert store.exists(gtfs_table_key(report.sha256, "stop_times"))
    assert "and wrote its tables" in report.summary()


def test_an_unchanged_zip_gets_the_tables_an_earlier_run_left_unwritten(
    store: LocalStore, state_dir: Path, make_feed: MakeFeed
) -> None:
    cta = FakeCta(make_feed())
    first = fetcher(cta, store, state_dir).run(NOW)
    store.delete(gtfs_table_key(first.sha256, "trips"))

    again = fetcher(cta, store, state_dir).run(LATER)

    assert not again.downloaded
    assert again.wrote_tables
    assert store.exists(gtfs_table_key(first.sha256, "trips"))


def test_a_zip_with_tables_is_not_written_again(
    store: LocalStore, state_dir: Path, make_feed: MakeFeed
) -> None:
    cta = FakeCta(make_feed())
    fetcher(cta, store, state_dir).run(NOW)

    again = fetcher(cta, store, state_dir).run(LATER)

    assert not again.wrote_tables
    assert again.summary().endswith("is unchanged")


def test_an_unchanged_zip_is_not_downloaded_but_is_seen_again(
    store: LocalStore, state_dir: Path, make_feed: MakeFeed
) -> None:
    cta = FakeCta(make_feed())
    first = fetcher(cta, store, state_dir).run(NOW)

    again = fetcher(cta, store, state_dir).run(LATER)

    assert not again.downloaded
    assert again.sha256 == first.sha256
    assert cta.requests[1].headers["If-None-Match"] == ETAG
    assert store.exists(sighting_key(first.sha256, date(2026, 11, 28)))


def test_a_changed_zip_is_stored_as_a_new_version(
    store: LocalStore, state_dir: Path, make_feed: MakeFeed
) -> None:
    cta = FakeCta(make_feed(marker="one"))
    first = fetcher(cta, store, state_dir).run(NOW)
    cta.data, cta.etag = make_feed(marker="two"), '"new"'

    second = fetcher(cta, store, state_dir).run(LATER)

    assert second.new_version
    assert second.sha256 != first.sha256
    saved = StateFile(state_dir).load()
    assert saved is not None
    assert saved.sha256 == second.sha256
    assert saved.validators.etag == '"new"'


def test_a_server_without_validators_is_compared_by_hash(
    store: LocalStore, state_dir: Path, make_feed: MakeFeed
) -> None:
    cta = FakeCta(make_feed(), etag=None)
    fetcher(cta, store, state_dir).run(NOW)

    again = fetcher(cta, store, state_dir).run(LATER)

    assert again.downloaded
    assert not again.new_version


def test_a_known_zip_missing_from_the_archive_is_downloaded_again(
    store: LocalStore, state_dir: Path, make_feed: MakeFeed
) -> None:
    cta = FakeCta(make_feed())
    first = fetcher(cta, store, state_dir).run(NOW)
    store.delete(zip_key(first.sha256))

    again = fetcher(cta, store, state_dir).run(LATER)

    assert "If-None-Match" not in cta.requests[1].headers
    assert again.new_version
    assert store.exists(zip_key(first.sha256))


def test_a_304_to_a_request_with_no_conditions_fails(store: LocalStore, state_dir: Path) -> None:
    def always_unchanged(request: httpx.Request) -> httpx.Response:
        return httpx.Response(304)

    client = httpx.Client(transport=httpx.MockTransport(always_unchanged))
    run = Fetcher(Downloader(client), store, StateFile(state_dir))

    with pytest.raises(DownloadError, match="no conditions"):
        run.run(NOW)


def test_a_failed_fetch_keeps_the_saved_state(
    store: LocalStore, state_dir: Path, make_feed: MakeFeed
) -> None:
    cta = FakeCta(make_feed())
    fetcher(cta, store, state_dir).run(NOW)
    saved = (state_dir / STATE_FILE_NAME).read_bytes()
    cta.data, cta.etag = b"<html>maintenance</html>", '"broken"'

    with pytest.raises(InvalidFeedError):
        fetcher(cta, store, state_dir).run(LATER)

    assert (state_dir / STATE_FILE_NAME).read_bytes() == saved


def test_every_fetch_rebuilds_the_service_date_map(
    store: LocalStore, state_dir: Path, make_feed: MakeFeed
) -> None:
    cta = FakeCta(make_feed())
    fetcher(cta, store, state_dir).run(NOW)
    store.delete(SERVICE_DATES_KEY)

    fetcher(cta, store, state_dir).run(LATER)

    assert store.exists(SERVICE_DATES_KEY)
