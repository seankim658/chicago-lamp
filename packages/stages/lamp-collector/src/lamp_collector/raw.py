"""Raw responses saved to the buffer exactly as CTA sent them, gzipped.

A file's name says which feed, poll, call and attempt it came from, so the raw
archive can be read without any other record.
"""

import gzip
from datetime import UTC, datetime

from lamp_schemas import CallId, Feed, raw_key
from lamp_storage import Store

from .feeds import FeedRequest
from .fetch import FetchResult
from .responses import Reading, read_response

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class RawWriter:
    def __init__(self, store: Store) -> None:
        self._store = store

    def write(self, call: CallId, result: FetchResult) -> str | None:
        """Save the response body, whatever its status, and return its key.

        Return None when the call got no response, so there is nothing to save.
        Writing the same call again with the same body is safe. A different body
        for the same call raises ObjectConflictError, since a raw file is never
        replaced.
        """
        if result.body is None:
            return None
        key = raw_key(result.request.feed, call)
        self._store.put_new(key, gzip.compress(result.body, mtime=0))
        return key


def read_saved(store: Store, key: str) -> Reading:
    """Read a saved raw response as if it had just arrived with HTTP status 200.

    The feed comes from the key's folder. A body saved from an error status
    reads as an error, since it isn't what the feed returns.
    """
    feed = Feed(key.split("/")[1])
    body = gzip.decompress(store.get(key))
    result = FetchResult(FeedRequest(feed, ""), _EPOCH, _EPOCH, http_status=200, body=body)
    return read_response(result)
