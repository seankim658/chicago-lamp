import json
from collections.abc import Callable

import pytest

Row = dict[str, object]


def journal_row(**overrides: object) -> Row:
    """A journal row for an answered bus call, with any column replaced."""
    row: Row = {
        "feed": "bus_vehicles",
        "poll_time_utc": "2026-11-25T04:30:00.000000+00:00",
        "call_index": 0,
        "attempt": 1,
        "request_url": "https://example.test/getvehicles?rt=22",
        "request_time_utc": "2026-11-25T04:30:00.001500+00:00",
        "response_time_utc": "2026-11-25T04:30:01.000000+00:00",
        "status": "ok",
        "error": None,
        "http_status": 200,
        "vehicle_count": 12,
        "raw_path": "raw/bus_vehicles/2026-11-24/20261125T043000Z-00-1.json.gz",
    }
    row.update(overrides)
    return row


def journal_lines(*rows: Row) -> bytes:
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


@pytest.fixture
def make_row() -> Callable[..., Row]:
    """Return a builder of journal rows, each with any column replaced."""
    return journal_row


@pytest.fixture
def make_journal() -> Callable[..., bytes]:
    """Return a builder of journal file contents from rows."""
    return journal_lines


@pytest.fixture(autouse=True)
def fake_aws_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give boto3 dummy credentials, so no test can reach a real account."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
