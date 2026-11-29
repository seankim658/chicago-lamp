"""What the last successful fetch found, kept on local disk between runs.

The file is written only after a fetch succeeds, so its modification time is
the time of the last success. Losing it costs one full download, since the
next fetch then asks CTA for the zip without conditions.
"""

import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from .download import Validators

logger = logging.getLogger(__name__)

STATE_FILE_NAME = "fetch-state.json"


@dataclass(frozen=True)
class FetchState:
    sha256: str
    validators: Validators


_STATE = TypeAdapter(FetchState)


class StateFile:
    def __init__(self, folder: Path) -> None:
        self._path = folder / STATE_FILE_NAME

    def load(self) -> FetchState | None:
        """Return the saved state, or None when there is none or it can't be read."""
        try:
            return _STATE.validate_json(self._path.read_bytes())
        except FileNotFoundError:
            return None
        except ValidationError as error:
            logger.warning("ignoring unreadable fetch state %s: %s", self._path, error)
            return None

    def save(self, state: FetchState) -> None:
        """Replace the file in one step, so a crash never leaves half of it."""
        handle, temporary = tempfile.mkstemp(dir=self._path.parent, prefix=".fetch-state.")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(_STATE.dump_json(state) + b"\n")
            Path(temporary).replace(self._path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
