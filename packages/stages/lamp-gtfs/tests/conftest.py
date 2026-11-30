import io
import zipfile
from collections.abc import Callable

import pytest
from lamp_gtfs.feed import REQUIRED_FILES

CORE_FILES = (*REQUIRED_FILES, "calendar.txt")
CALENDAR_HEADER = (
    "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date"
)


def build_zip(names: tuple[str, ...], marker: str) -> bytes:
    """A zip holding each named file, with marker in each so feeds can differ.

    The calendar runs every day of November 2026, so a service date map can be built.
    """
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, _content(name, marker))
    return buffer.getvalue()


def _content(name: str, marker: str) -> str:
    if name == "calendar.txt":
        return f"{CALENDAR_HEADER}\n{marker},1,1,1,1,1,1,1,20261101,20261130\n"
    return f"made_up_column\n{marker}\n"


@pytest.fixture
def make_feed() -> Callable[..., bytes]:
    """Return a builder of tiny GTFS zips that hold no CTA data."""

    def make(names: tuple[str, ...] = CORE_FILES, marker: str = "version one") -> bytes:
        """Return a zip of names, or of the core files and calendar.txt."""
        return build_zip(names, marker)

    return make


@pytest.fixture(autouse=True)
def fake_aws_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give boto3 dummy credentials, so no test can reach a real account."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
