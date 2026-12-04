"""One service date's inference, done mode by mode.

Each mode gathers its inputs once, then writes each of its outputs. A mode
whose inputs can't be gathered writes none of its outputs, leaving their
earlier files in place, but the other modes still run. After gathering, each
output stands alone, so one that fails leaves the others written and its own
earlier file in place. Each mode works in its own folder with its own DuckDB
connection, so nothing one mode builds can reach another's outputs.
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
from lamp_duck import connect
from lamp_storage import StorageError

from .inputs import InvalidInputError, MissingInputError
from .invariants import BrokenInvariantError
from .settings import DEFAULT_MEMORY_LIMIT_MB

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Workspace:
    """Where a date's temporary files go, and how much memory DuckDB uses before spilling there."""

    folder: Path
    memory_limit_mb: int = DEFAULT_MEMORY_LIMIT_MB


@dataclass(frozen=True)
class WorkArea:
    """One mode's work folder for a service date, and a DuckDB connection that spills there."""

    day: date
    folder: Path
    connection: duckdb.DuckDBPyConnection


@dataclass(frozen=True)
class Written:
    key: str
    rows: int


class Gathering[G](Protocol):
    """How one mode gathers a service date's inputs into its work area."""

    @property
    def mode(self) -> str: ...

    def gather(self, area: WorkArea) -> G: ...


class Output[G](Protocol):
    """One file inference writes for each service date, replacing any earlier one."""

    @property
    def name(self) -> str: ...

    def write(self, gathered: G) -> Written: ...


class ModeRun(Protocol):
    @property
    def mode(self) -> str: ...

    def infer(self, area: WorkArea) -> bool: ...


# What a failing date or output raises. Anything else is a bug and stops the run.
INFERENCE_ERRORS = (
    MissingInputError,
    InvalidInputError,
    BrokenInvariantError,
    StorageError,
    duckdb.Error,
    OSError,
)


class ModeWork[G]:
    """A mode's gathering and the outputs written from what it gathers."""

    def __init__(self, gathering: Gathering[G], outputs: Sequence[Output[G]]) -> None:
        self._gathering = gathering
        self._outputs = tuple(outputs)

    @property
    def mode(self) -> str:
        return self._gathering.mode

    def infer(self, area: WorkArea) -> bool:
        """Write every output of the mode, and return whether all of them were written."""
        try:
            gathered = self._gathering.gather(area)
        except INFERENCE_ERRORS as error:
            logger.error(
                "could not gather %s inputs for service date %s: %s", self.mode, area.day, error
            )
            return False
        results = [_write(output, gathered, area.day) for output in self._outputs]
        return all(results)


class DayInference:
    def __init__(self, workspace: Workspace, modes: Sequence[ModeRun]) -> None:
        self._workspace = workspace
        self._modes = tuple(modes)

    def infer(self, day: date) -> bool:
        """Write every mode's outputs for the service date, and return whether all were written."""
        results = [self._infer_mode(mode, day) for mode in self._modes]
        return all(results)

    def _infer_mode(self, mode: ModeRun, day: date) -> bool:
        with TemporaryDirectory(dir=self._workspace.folder) as name:
            folder = Path(name)
            with closing(connect(folder, self._workspace.memory_limit_mb)) as connection:
                return mode.infer(WorkArea(day, folder, connection))


def _write[G](output: Output[G], gathered: G, day: date) -> bool:
    try:
        written = output.write(gathered)
    except INFERENCE_ERRORS as error:
        logger.error("could not write %s for service date %s: %s", output.name, day, error)
        return False
    logger.info("inferred %s: %d rows into %s", day, written.rows, written.key)
    return True
