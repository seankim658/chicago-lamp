"""A check that a scheduled batch stage keeps succeeding.

Each stage rewrites its state file only after a success, so the file's
modification time is the time of the last success.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path


@dataclass(frozen=True)
class Stage:
    """A batch stage, named as its problems are, with how long it may go without a success."""

    name: str
    success: str
    max_age: timedelta


# The fetch runs every 6 hours, so this allows three failed runs in a row. CTA
# keeps only its current GTFS zip online, so a version published while fetches
# fail is lost for good.
GTFS_FETCH = Stage("gtfs", "fetch", timedelta(hours=24))
# Compaction runs nightly, so this alerts within about 2 hours of a night it
# fails, before the next night's run.
COMPACT_RUN = Stage("compact", "nightly run", timedelta(hours=26))
# Inference runs straight after each nightly compaction that succeeds, so this
# too alerts within about 2 hours of a night it fails or doesn't run.
INFER_RUN = Stage("infer", "nightly run", timedelta(hours=26))
# Publishing runs straight after each nightly inference that succeeds, so this
# too alerts within about 2 hours of a night it fails or doesn't run.
PUBLISH_RUN = Stage("publish", "nightly run", timedelta(hours=26))


def stage_problem(stage: Stage, state_file: Path, now: datetime) -> str | None:
    """Describe what is wrong with the stage's last success, or return None when it is recent."""
    try:
        modified = datetime.fromtimestamp(state_file.stat().st_mtime, UTC)
    except FileNotFoundError:
        return f"{stage.name}: no {stage.success} has succeeded, since {state_file} does not exist"
    except OSError as error:
        return f"{stage.name}: can't read {state_file}: {error.strerror}"
    if now - modified <= stage.max_age:
        return None
    return f"{stage.name}: no {stage.success} has succeeded since {modified:%Y-%m-%d %H:%M} UTC"
