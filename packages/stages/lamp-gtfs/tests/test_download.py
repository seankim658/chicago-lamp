import httpx
import pytest
from lamp_gtfs import download
from lamp_gtfs.download import Downloaded, Downloader, DownloadError, NotModified, Validators

URL = "https://schedule.example/google_transit.zip"
ETAG = '"030b26e4071dd1:0"'
LAST_MODIFIED = "Tue, 10 Nov 2026 18:22:24 GMT"


def downloader(handler: httpx.MockTransport) -> Downloader:
    return Downloader(httpx.Client(transport=handler), URL)


def answer(response: httpx.Response) -> tuple[httpx.MockTransport, list[httpx.Request]]:
    """A transport that gives response to every request, and the requests it saw."""
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return response

    return httpx.MockTransport(handle), seen


def test_a_first_download_asks_without_conditions_and_keeps_the_validators() -> None:
    headers = {"ETag": ETAG, "Last-Modified": LAST_MODIFIED}
    transport, seen = answer(httpx.Response(200, content=b"zip bytes", headers=headers))

    result = downloader(transport).download(None)

    assert result == Downloaded(b"zip bytes", Validators(ETAG, LAST_MODIFIED))
    assert "If-None-Match" not in seen[0].headers
    assert "If-Modified-Since" not in seen[0].headers


def test_known_validators_are_sent_back_as_conditions() -> None:
    transport, seen = answer(httpx.Response(304))

    result = downloader(transport).download(Validators(ETAG, LAST_MODIFIED))

    assert result == NotModified()
    assert seen[0].headers["If-None-Match"] == ETAG
    assert seen[0].headers["If-Modified-Since"] == LAST_MODIFIED


def test_a_reply_without_validators_keeps_none() -> None:
    transport, _ = answer(httpx.Response(200, content=b"zip bytes"))

    result = downloader(transport).download(None)

    assert result == Downloaded(b"zip bytes", Validators())


def test_an_error_status_is_named() -> None:
    transport, _ = answer(httpx.Response(503))

    with pytest.raises(DownloadError, match="answered HTTP 503"):
        downloader(transport).download(None)


def test_a_failed_connection_is_a_download_error() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(DownloadError, match="connection refused"):
        downloader(httpx.MockTransport(refuse)).download(None)


def test_a_body_past_the_limit_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(download, "MAX_ZIP_BYTES", 4)
    transport, _ = answer(httpx.Response(200, content=b"12345"))

    with pytest.raises(DownloadError, match="more than the limit of 4 bytes"):
        downloader(transport).download(None)


def test_the_schedule_client_follows_a_moved_file() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/old.zip":
            return httpx.Response(301, headers={"Location": "/google_transit.zip"})
        return httpx.Response(200, content=b"zip bytes")

    client = download.schedule_client(httpx.MockTransport(handle))

    result = Downloader(client, "https://schedule.example/old.zip").download(None)

    assert result == Downloaded(b"zip bytes", Validators())
