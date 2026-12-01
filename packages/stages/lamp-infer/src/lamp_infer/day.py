"""One service date's inference, which gathers the date's inputs once and writes each output.

Inputs that can't be gathered stop the whole date, leaving its earlier outputs
in place. After that each output stands alone, so one that fails leaves the
others written and its own earlier file in place. A date no GTFS version has
service on is still inferred, since its observed times stand without a
schedule.
"""

import logging
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

import duckdb
from lamp_duck import connect, quote
from lamp_storage import StorageError, Store

from .inputs import BusInputs, InputLoader, InvalidInputError, MissingInputError
from .schedule import static_version
from .settings import DEFAULT_MEMORY_LIMIT_MB
from .tables import BUS_PINGS
from .trips import TripPingCounts, build_trip_pings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Workspace:
    """Where a date's temporary files go, and how much memory DuckDB uses before spilling there."""

    folder: Path
    memory_limit_mb: int = DEFAULT_MEMORY_LIMIT_MB


@dataclass(frozen=True)
class GatheredServiceDay:
    """A service date's inputs in a work folder, with a DuckDB connection that can read them."""

    day: date
    folder: Path
    bus: BusInputs
    static_version: str | None
    trip_pings: TripPingCounts
    connection: duckdb.DuckDBPyConnection


@dataclass(frozen=True)
class Written:
    key: str
    rows: int


class Output(Protocol):
    """One file inference writes for each service date, replacing any earlier one."""

    @property
    def name(self) -> str: ...

    def write(self, gathered: GatheredServiceDay) -> Written: ...


# What a failing date or output raises. Anything else is a bug and stops the run.
INFERENCE_ERRORS = (MissingInputError, InvalidInputError, StorageError, duckdb.Error, OSError)


class DayInference:
    def __init__(self, store: Store, workspace: Workspace, outputs: Sequence[Output]) -> None:
        self._store = store
        self._workspace = workspace
        self._outputs = tuple(outputs)

    def infer(self, day: date) -> bool:
        """Write every output of the service date, and return whether all of them were written."""
        with TemporaryDirectory(dir=self._workspace.folder) as folder:
            limit = self._workspace.memory_limit_mb
            with closing(connect(Path(folder), limit)) as connection:
                try:
                    gathered = self._gather(day, Path(folder), connection)
                except INFERENCE_ERRORS as error:
                    logger.error("could not infer service date %s: %s", day, error)
                    return False
                results = [_write(output, gathered) for output in self._outputs]
        return all(results)

    def _gather(
        self, day: date, folder: Path, connection: duckdb.DuckDBPyConnection
    ) -> GatheredServiceDay:
        bus = InputLoader(self._store, connection).bus(day, folder)
        version = static_version(connection, bus.service_dates, day)
        _create_ping_view(connection, bus)
        trip_pings = build_trip_pings(connection, day)
        if version is None:
            logger.warning(
                "service date %s has no GTFS version, so its events will have no schedule columns",
                day,
            )
        logger.info(
            "gathered service date %s with GTFS version %s: %d bus pings in trips, "
            "%d behind where their trip had reached, %d with no trip",
            day,
            version,
            trip_pings.kept,
            trip_pings.behind,
            trip_pings.without_trip,
        )
        return GatheredServiceDay(day, folder, bus, version, trip_pings, connection)


def _create_ping_view(connection: duckdb.DuckDBPyConnection, bus: BusInputs) -> None:
    files = ", ".join(quote(str(path)) for path in bus.ping_files)
    # The view name is a constant and the paths quoted literals, so nothing is injected.
    query = f"CREATE VIEW {BUS_PINGS} AS SELECT * FROM read_parquet([{files}])"  # noqa: S608
    connection.execute(query)


def _write(output: Output, gathered: GatheredServiceDay) -> bool:
    try:
        written = output.write(gathered)
    except INFERENCE_ERRORS as error:
        logger.error("could not write %s for service date %s: %s", output.name, gathered.day, error)
        return False
    logger.info("inferred %s: %d rows into %s", gathered.day, written.rows, written.key)
    return True
