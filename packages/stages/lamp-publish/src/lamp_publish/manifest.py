"""The manifest, index.json, which lists every published file for the website and users' tools.

Its format is a published interface, like the files it lists. A change that
would break a reader raises MANIFEST_VERSION. Each file's coverage counts are
the record, and its percentage is kept beside them for readers' convenience.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime

from lamp_schemas import Feed, Mode
from pydantic import AwareDatetime, TypeAdapter, ValidationError

from .coverage import FeedCoverage
from .files import FileKind, PublicFile, public_key

MANIFEST_VERSION = 1
NOTICE = (
    "This data is provided by the Chicago Transit Authority and is subject to CTA's "
    "Developer License Agreement. Chicago LAMP is not affiliated with or endorsed by CTA."
)
DICTIONARY_URL = "https://chicago-lamp.com/docs/data-dictionary"


class InvalidManifestError(Exception):
    """A manifest that can't be read, or that this code can't safely rewrite."""


@dataclass(frozen=True)
class FeedCoverageEntry:
    """How much of one feed's polling succeeded in an event file's service hours."""

    feed: Feed
    scheduled_polls: int
    successful_polls: int
    percent: float

    def __post_init__(self) -> None:
        if not 0 <= self.successful_polls <= self.scheduled_polls:
            raise ValueError(
                f"successful polls must be from 0 to the {self.scheduled_polls} scheduled, "
                f"got {self.successful_polls} for {self.feed}"
            )
        expected = coverage_percent(self.scheduled_polls, self.successful_polls)
        if self.percent != expected:
            raise ValueError(f"percent must be {expected} for {self.feed}, got {self.percent}")


@dataclass(frozen=True)
class FileEntry:
    """One published file.

    Coverage is None for a trip coverage file, which it doesn't apply to, and
    for an event file whose coverage couldn't be worked out.
    """

    path: str
    kind: FileKind
    mode: Mode
    service_date: date
    rows: int
    size_bytes: int
    pipeline_version: str | None
    written_at: AwareDatetime
    coverage: tuple[FeedCoverageEntry, ...] | None

    def __post_init__(self) -> None:
        expected = public_key(self.kind, self.mode, self.service_date)
        if self.path != expected:
            raise ValueError(f"path must be {expected!r}, got {self.path!r}")
        if self.rows < 0 or self.size_bytes < 0:
            raise ValueError(
                f"rows and size must not be negative, got {self.rows} and {self.size_bytes}"
            )
        if self.kind == FileKind.TRIP_COVERAGE and self.coverage is not None:
            raise ValueError(f"a trip coverage file has no feed coverage, got one for {self.path}")


@dataclass(frozen=True)
class Manifest:
    generated_at: AwareDatetime
    files: tuple[FileEntry, ...]

    def with_files(self, entries: tuple[FileEntry, ...], now: datetime) -> "Manifest":
        """Replace the entries for the same paths, keep every other, and stamp the time."""
        by_path = {entry.path: entry for entry in self.files}
        by_path.update((entry.path, entry) for entry in entries)
        ordered = sorted(by_path.values(), key=lambda entry: (entry.service_date, entry.path))
        return replace(self, generated_at=now, files=tuple(ordered))


@dataclass(frozen=True)
class _Document:
    """The manifest as it is written, with what every manifest carries."""

    manifest_version: int
    generated_at: AwareDatetime
    notice: str
    dictionary: str
    files: tuple[FileEntry, ...]


_DOCUMENT = TypeAdapter(_Document)


def file_entry(public_file: PublicFile, coverage: Sequence[FeedCoverage] | None) -> FileEntry:
    """The manifest's entry for a published file, with its feeds' coverage if any."""
    file = public_file.file
    feeds = None
    if coverage is not None:
        feeds = tuple(
            FeedCoverageEntry(
                each.feed,
                each.scheduled_polls,
                each.successful_polls,
                coverage_percent(each.scheduled_polls, each.successful_polls),
            )
            for each in coverage
        )
    return FileEntry(
        file.target,
        file.kind,
        file.mode,
        file.day,
        public_file.stats.rows,
        public_file.size,
        public_file.stats.pipeline_version,
        public_file.written_at,
        feeds,
    )


def coverage_percent(scheduled_polls: int, successful_polls: int) -> float:
    """The share of scheduled polls that succeeded, from 0 to 100, to two places."""
    if scheduled_polls == 0:
        return 0.0
    return round(100 * successful_polls / scheduled_polls, 2)


def encode(manifest: Manifest) -> bytes:
    document = _Document(
        MANIFEST_VERSION, manifest.generated_at, NOTICE, DICTIONARY_URL, manifest.files
    )
    return _DOCUMENT.dump_json(document) + b"\n"


def decode(data: bytes) -> Manifest:
    """Read a manifest this code wrote, or raise InvalidManifestError.

    A manifest of another version is refused, since rewriting it with this
    version's fields could drop what a newer version added.
    """
    try:
        document = _DOCUMENT.validate_json(data, strict=True)
    except ValidationError as error:
        raise InvalidManifestError(f"the manifest is not valid: {error}") from error
    if document.manifest_version != MANIFEST_VERSION:
        raise InvalidManifestError(
            f"manifest_version must be {MANIFEST_VERSION}, got {document.manifest_version}"
        )
    return Manifest(document.generated_at, document.files)
