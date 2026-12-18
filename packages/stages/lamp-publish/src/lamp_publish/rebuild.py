"""Rebuild the manifest from the files in the public bucket, for when it is lost or damaged.

Every published file is read again, so a rebuild is slow and is never part of
the nightly run. A file's written time is when the bucket last wrote it, and an
event file's coverage is worked out again from the coverage logs.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime

from lamp_storage import StorageError, Store

from .coverage import CoverageReader
from .files import PublicFile, PublishedFile, parse_public_key
from .manifest import FileEntry, Manifest, file_entry
from .manifest_store import MANIFEST_KEY, NOTICE_KEY
from .stats import UnreadableFileError, file_stats

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RebuiltManifest:
    """A manifest of the published files, and whether it describes every one in full."""

    manifest: Manifest
    complete: bool


@dataclass(frozen=True)
class _Rebuilt:
    entry: FileEntry | None
    complete: bool


class ManifestRebuilder:
    def __init__(self, public: Store, coverage: CoverageReader) -> None:
        self._public = public
        self._coverage = coverage

    def rebuild(self, now: datetime) -> RebuiltManifest:
        """List every published file the bucket holds. Raises StorageError when it can't list them.

        A file that can't be read is left out, and an event file whose coverage
        can't be worked out is listed without it. Either leaves it incomplete.
        """
        results = [self._rebuild_entry(file) for file in self._published_files()]
        entries = tuple(result.entry for result in results if result.entry is not None)
        complete = all(result.complete for result in results)
        return RebuiltManifest(Manifest(now, ()).with_files(entries, now), complete)

    def _published_files(self) -> Iterator[PublishedFile]:
        for key in self._public.list_keys():
            file = parse_public_key(key)
            if file is not None:
                yield file
            elif key not in (MANIFEST_KEY, NOTICE_KEY):
                logger.warning("left %s out of the manifest, since it is not a published file", key)

    def _rebuild_entry(self, file: PublishedFile) -> _Rebuilt:
        described = self._describe(file)
        if described is None:
            return _Rebuilt(None, complete=False)
        if not file.has_coverage:
            return _Rebuilt(file_entry(described, None), complete=True)
        coverage = self._coverage.measure(file.mode, file.day)
        return _Rebuilt(file_entry(described, coverage), complete=coverage is not None)

    def _describe(self, file: PublishedFile) -> PublicFile | None:
        try:
            data = self._public.get(file.target)
            written_at = self._public.last_modified(file.target)
        except StorageError as error:
            logger.error(
                "left %s out of the manifest, since it can't be read: %s", file.target, error
            )
            return None
        try:
            stats = file_stats(data)
        except UnreadableFileError as error:
            logger.error("left %s out of the manifest, since %s", file.target, error)
            return None
        return PublicFile(file, len(data), stats, written_at)
