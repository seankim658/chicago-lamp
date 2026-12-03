"""What every batch stage needs to share one small host safely.

A lock keeps batch runs from overlapping, and a state file records each
nightly success for the host's health check.
"""

from .state import record_success

__all__ = [
    "record_success",
]
