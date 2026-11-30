"""The schedule archive in object storage.

Each distinct zip is stored once under gtfs/{sha256}.zip. Each Chicago date on
which a zip is seen gets its own object under gtfs/seen/{date}/{sha256}.json,
so first-seen and last-seen dates come from listing those, and no object is
ever rewritten. A sighting is written only after its zip is stored.
"""

import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

from lamp_storage import Store

from .feed import check_feed

ZIP_PREFIX = "gtfs/"
SEEN_PREFIX = "gtfs/seen/"
# Other files sit under gtfs/ too, so a stored zip is told apart by its whole key.
_ZIP_KEY = re.compile(r"gtfs/(?P<sha256>[0-9a-f]{64})\.zip")
_SIGHTING_KEY = re.compile(r"gtfs/seen/(?P<date>\d{4}-\d{2}-\d{2})/(?P<sha256>[0-9a-f]{64})\.json")


@dataclass(frozen=True)
class Sighting:
    sha256: str
    seen_on: date


@dataclass(frozen=True)
class Added:
    sha256: str
    new_version: bool


class GtfsArchive:
    def __init__(self, store: Store) -> None:
        self._store = store

    def add(self, data: bytes, seen_on: date) -> Added:
        """Check data is a GTFS feed, store it unless already there, and record it as seen.

        Raise InvalidFeedError, and store nothing, when data is not a GTFS feed.
        """
        check_feed(data)
        sha256 = hashlib.sha256(data).hexdigest()
        new_version = not self.has_version(sha256)
        if new_version:
            self._store.put_new(zip_key(sha256), data)
        self.record_sighting(sha256, seen_on)
        return Added(sha256, new_version)

    def versions(self) -> Iterator[str]:
        """The SHA-256 of every stored zip, in sorted order."""
        for key in self._store.list_keys(ZIP_PREFIX):
            match = _ZIP_KEY.fullmatch(key)
            if match is not None:
                yield match["sha256"]

    def sightings(self) -> Iterator[Sighting]:
        """Every recorded sighting, read from its key, in date order."""
        for key in self._store.list_keys(SEEN_PREFIX):
            match = _SIGHTING_KEY.fullmatch(key)
            if match is not None:
                yield Sighting(match["sha256"], date.fromisoformat(match["date"]))

    def has_version(self, sha256: str) -> bool:
        return self._store.exists(zip_key(sha256))

    def record_sighting(self, sha256: str, seen_on: date) -> None:
        """Record that the stored zip was seen on a date. Recording it again does nothing."""
        self._store.put_new(sighting_key(sha256, seen_on), _sighting(sha256, seen_on))


def zip_key(sha256: str) -> str:
    return f"{ZIP_PREFIX}{sha256}.zip"


def sighting_key(sha256: str, seen_on: date) -> str:
    return f"{SEEN_PREFIX}{seen_on.isoformat()}/{sha256}.json"


def _sighting(sha256: str, seen_on: date) -> bytes:
    """The same bytes for every write of one sighting, so a repeat is never a conflict."""
    body = {"date": seen_on.isoformat(), "sha256": sha256}
    return (json.dumps(body, sort_keys=True) + "\n").encode()
