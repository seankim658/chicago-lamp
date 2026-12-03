"""The record of a batch stage's last nightly run that wrote every output of every date.

The file is on local disk and is rewritten only after such a run, so its
modification time is the time of the last success, which the collector
host's health check reads.
"""

import json
import os
import tempfile
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path


def record_success(path: Path, days: Sequence[date], finished: datetime) -> None:
    """Replace the file in one step, so a crash never leaves half of it."""
    state = {"dates": [day.isoformat() for day in days], "finished_utc": finished.isoformat()}
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(json.dumps(state) + "\n")
        Path(temporary).replace(path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
