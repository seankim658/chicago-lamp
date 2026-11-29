import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from lamp_collector.feeds import FeedRequest, bus_vehicles, gtfs_realtime, train_positions
from lamp_collector.fetch import Failure, FetchResult
from lamp_collector.raw import RawWriter
from lamp_schemas import CallId, Feed, raw_key
from lamp_storage import LocalStore, ObjectConflictError

# 10:30 pm on 24 November in Chicago.
POLL = datetime(2026, 11, 25, 4, 30, 0, tzinfo=UTC)
CALL = CallId(POLL, call_index=3, attempt=1)
BODY = b'{"bustime-response": {"vehicle": []}}'


def response(request: FeedRequest, body: bytes | None, status: int | None = 200) -> FetchResult:
    return FetchResult(request, POLL, POLL, http_status=status, body=body)


@pytest.fixture
def store(tmp_path: Path) -> LocalStore:
    return LocalStore(tmp_path)


def stored(store: LocalStore, key: str) -> bytes:
    return gzip.decompress(store.get(key))


def test_writing_a_response_stores_its_body_gzipped(store: LocalStore) -> None:
    key = RawWriter(store).write(CALL, response(bus_vehicles(["22"]), BODY))

    assert key == raw_key(Feed.BUS_VEHICLES, CALL)
    assert stored(store, key) == BODY


def test_a_response_with_an_error_status_is_still_stored(store: LocalStore) -> None:
    key = RawWriter(store).write(CALL, response(train_positions(), b"busy", status=503))

    assert key is not None
    assert stored(store, key) == b"busy"


def test_an_xml_error_from_gtfs_realtime_is_stored_under_pb(store: LocalStore) -> None:
    body = b"<error><errCd>102</errCd></error>"
    request = gtfs_realtime(Feed.GTFSRT_TRIP_UPDATES)

    key = RawWriter(store).write(CALL, response(request, body))

    assert key is not None
    assert key.endswith(".pb.gz")
    assert stored(store, key) == body


def test_a_call_with_no_response_stores_nothing(store: LocalStore) -> None:
    failed = FetchResult(
        train_positions(), POLL, failure=Failure.TIMEOUT, error="ReadTimeout: timed out"
    )

    assert RawWriter(store).write(CALL, failed) is None
    assert list(store.list_keys()) == []


def test_writing_the_same_response_twice_is_safe(store: LocalStore) -> None:
    writer = RawWriter(store)
    result = response(bus_vehicles(["22"]), BODY)

    assert writer.write(CALL, result) == writer.write(CALL, result)
    assert len(list(store.list_keys())) == 1


def test_a_different_body_for_a_call_already_stored_is_refused(store: LocalStore) -> None:
    writer = RawWriter(store)
    writer.write(CALL, response(bus_vehicles(["22"]), BODY))

    with pytest.raises(ObjectConflictError):
        writer.write(CALL, response(bus_vehicles(["22"]), b"{}"))
    assert stored(store, raw_key(Feed.BUS_VEHICLES, CALL)) == BODY


def test_every_recorded_response_is_stored_unchanged(cta_fixtures: Path, store: LocalStore) -> None:
    writer = RawWriter(store)
    entries = [json.loads(line) for line in (cta_fixtures / "calls.jsonl").read_text().splitlines()]
    recorded = [entry for entry in entries if entry["file"] is not None]

    for number, entry in enumerate(recorded):
        body = (cta_fixtures / entry["file"]).read_bytes()
        call = CallId(POLL + timedelta(seconds=number), 0, 1)
        request = FeedRequest(Feed(entry["feed"]), entry["url"])

        key = writer.write(call, response(request, body, entry["http_status"]))

        assert key is not None
        assert stored(store, key) == body
