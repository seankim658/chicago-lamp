"""Download CTA's GTFS zip, asking CTA to skip the body when the zip is unchanged."""

from dataclasses import dataclass

import httpx

SCHEDULE_URL = "https://www.transitchicago.com/downloads/sch_data/google_transit.zip"

# CTA's zip is about 50 MB. A body far past that is refused before it fills memory.
MAX_ZIP_BYTES = 500 * 1024 * 1024

_TIMEOUT = httpx.Timeout(60.0, connect=10.0)


class DownloadError(Exception):
    """CTA gave no zip, or one too large to hold."""


@dataclass(frozen=True)
class Validators:
    """What CTA sent to identify a zip, sent back to ask whether it changed."""

    etag: str | None = None
    last_modified: str | None = None


@dataclass(frozen=True)
class Downloaded:
    data: bytes
    validators: Validators


@dataclass(frozen=True)
class NotModified:
    """CTA says the zip is the one the validators identify."""


def schedule_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """A client that follows redirects, so a moved file is still found."""
    return httpx.Client(
        transport=transport,
        timeout=_TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": "chicago-lamp"},
    )


class Downloader:
    def __init__(self, client: httpx.Client, url: str = SCHEDULE_URL) -> None:
        self._client = client
        self._url = url

    def download(self, validators: Validators | None) -> Downloaded | NotModified:
        """Raise DownloadError on any answer other than 200 or 304, or a failed call."""
        try:
            with self._client.stream("GET", self._url, headers=_conditions(validators)) as reply:
                return self._read(reply)
        except httpx.HTTPError as error:
            raise DownloadError(f"could not download {self._url}: {error}") from error

    def _read(self, reply: httpx.Response) -> Downloaded | NotModified:
        if reply.status_code == httpx.codes.NOT_MODIFIED:
            return NotModified()
        if reply.status_code != httpx.codes.OK:
            raise DownloadError(f"{self._url} answered HTTP {reply.status_code}")
        found = Validators(reply.headers.get("ETag"), reply.headers.get("Last-Modified"))
        return Downloaded(_body(reply, self._url), found)


def _conditions(validators: Validators | None) -> dict[str, str]:
    headers: dict[str, str] = {}
    if validators is None:
        return headers
    if validators.etag is not None:
        headers["If-None-Match"] = validators.etag
    if validators.last_modified is not None:
        headers["If-Modified-Since"] = validators.last_modified
    return headers


def _body(reply: httpx.Response, url: str) -> bytes:
    body = bytearray()
    for chunk in reply.iter_bytes():
        body.extend(chunk)
        if len(body) > MAX_ZIP_BYTES:
            raise DownloadError(f"{url} sent more than the limit of {MAX_ZIP_BYTES} bytes")
    return bytes(body)
