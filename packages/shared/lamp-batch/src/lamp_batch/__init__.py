"""What every batch stage needs to share one small host safely.

A lock keeps batch runs from overlapping, and a state file records each
nightly success for the host's health check. Each run under the lock logs
the most memory it held, which is what each stage's memory cap is set from.
"""

from .lock import BatchLockError, batch_lock, run_locked
from .state import record_success

__all__ = [
    "BatchLockError",
    "batch_lock",
    "record_success",
    "run_locked",
]
