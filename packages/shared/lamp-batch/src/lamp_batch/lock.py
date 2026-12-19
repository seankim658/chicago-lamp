"""A lock that lets only one batch run use the host at a time.

Batch stages each take a large share of a small host's memory, so a run
waits for the lock while another holds it, and logs how long it waited.
The lock is an advisory lock on a local file, which the kernel releases
when its holder exits, however it exits. With no lock file set, runs don't
wait for each other, which suits a host with room for them all.
"""

import fcntl
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from .memory import log_peak_memory

logger = logging.getLogger(__name__)


class BatchLockError(OSError):
    """The lock file can't be opened, so the run can't take the lock."""


@contextmanager
def batch_lock(path: Path | None, clock: Callable[[], float] = time.monotonic) -> Iterator[None]:
    """Hold the lock on the file for the body, waiting while another run holds it.

    The file is created when missing. Raise BatchLockError when it can't be
    opened, such as when its folder doesn't exist.
    """
    if path is None:
        yield
        return
    try:
        opened = path.open("a", encoding="utf-8")
    except OSError as error:
        raise BatchLockError(f"can't open the batch lock {path}: {error.strerror}") from error
    with opened as file:
        _acquire(file, path, clock)
        try:
            yield
        finally:
            fcntl.flock(file, fcntl.LOCK_UN)


def _acquire(file: IO[str], path: Path, clock: Callable[[], float]) -> None:
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        logger.info("waiting for the batch lock %s, which another batch run holds", path)
        started = clock()
        fcntl.flock(file, fcntl.LOCK_EX)
        logger.info("waited %.0f s for the batch lock %s", clock() - started, path)


def run_locked(path: Path | None, run: Callable[[], int], unusable_lock: int) -> int:
    """Return the exit code of run under the lock, or unusable_lock if the lock can't open.

    A run that returns logs the most memory the process held, whatever its
    exit code, so a stage's memory cap can be set from its real runs.
    """
    try:
        with batch_lock(path):
            code = run()
    except BatchLockError as error:
        logger.error("%s", error)
        return unusable_lock
    log_peak_memory()
    return code
