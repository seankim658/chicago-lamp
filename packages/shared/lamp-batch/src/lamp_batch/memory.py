"""The most memory a batch run held, logged so a stage's memory cap can follow real runs."""

import logging
import resource
import sys

logger = logging.getLogger(__name__)


def peak_memory_mb() -> int:
    """The most memory the process has held, DuckDB's included, since it runs in the process."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux counts in kilobytes and macOS in bytes.
    if sys.platform == "darwin":
        return peak // (1024 * 1024)
    return peak // 1024


def log_peak_memory() -> None:
    logger.info("held at most %d MB of memory", peak_memory_mb())
