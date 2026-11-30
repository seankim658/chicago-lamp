"""Raw responses fetched from storage several at a time, unzipped and returned in order.

Only one batch is held in memory at once, so a date of tens of thousands of
responses streams through.
"""

import gzip
import zlib
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import batched

from lamp_storage import MAX_CONNECTIONS, Store

# One thread for each connection a store keeps, so every request reuses one.
FETCH_WORKERS = MAX_CONNECTIONS
_BATCH_SIZE = 64


class InvalidRawFileError(ValueError):
    """A raw file in storage is not the gzip file the collector wrote."""


def fetch_bodies(store: Store, keys: Iterable[str]) -> Iterator[tuple[str, bytes]]:
    """Yield each key with its unzipped body, in the order of keys."""
    with ThreadPoolExecutor(max_workers=FETCH_WORKERS) as pool:
        for batch in batched(keys, _BATCH_SIZE):
            bodies = pool.map(lambda key: _unzipped(store, key), batch)
            yield from zip(batch, bodies, strict=True)


def _unzipped(store: Store, key: str) -> bytes:
    data = store.get(key)
    try:
        return gzip.decompress(data)
    except (OSError, EOFError, zlib.error) as error:
        raise InvalidRawFileError(f"raw file {key} is not a whole gzip file: {error}") from None
