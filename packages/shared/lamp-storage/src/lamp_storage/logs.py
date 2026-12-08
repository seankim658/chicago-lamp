"""Log setup for a process that holds object storage keys, with the keys removed from every line.

botocore logs requests only below INFO, but every line, its arguments and any
traceback still pass through key removal, as a backstop.

Under systemd, journald stores every line of standard error as INFO unless the
line starts with a syslog priority such as "<4>". Lines written to the journal
get that prefix, so `journalctl -p warning` finds warnings and errors.
"""

import io
import logging
import os
import sys
from collections.abc import Sequence
from typing import TextIO

FORMAT = "%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s"
REDACTED = "REDACTED"

_JOURNAL_PRIORITIES = {
    logging.CRITICAL: 2,
    logging.ERROR: 3,
    logging.WARNING: 4,
    logging.INFO: 6,
    logging.DEBUG: 7,
}
_DEFAULT_PRIORITY = 6


def writes_to_journal(stream: TextIO) -> bool:
    """Return whether stream is the journal stream systemd gave this service.

    systemd names that stream's device and inode in JOURNAL_STREAM. Child
    processes inherit the variable, so it only counts when it names this stream.
    """
    expected = os.environ.get("JOURNAL_STREAM")
    if not expected:
        return False
    try:
        info = os.fstat(stream.fileno())
    except (OSError, ValueError, io.UnsupportedOperation):
        # An in-memory or closed stream has no file, so it can't be the journal.
        return False
    return expected == f"{info.st_dev}:{info.st_ino}"


def with_journal_priority(text: str, level: int) -> str:
    """Start every line with the level's syslog priority, which journald reads and removes.

    journald stores each line of a traceback as its own entry, so each line needs the prefix.
    """
    priority = _JOURNAL_PRIORITIES.get(level, _DEFAULT_PRIORITY)
    return "\n".join(f"<{priority}>{line}" for line in text.split("\n"))


class _SecretRemovingFormatter(logging.Formatter):
    def __init__(self, secrets: Sequence[str], *, journal: bool) -> None:
        super().__init__(FORMAT)
        # Longest first, so a secret that contains another is removed whole.
        self._secrets = sorted((secret for secret in secrets if secret), key=len, reverse=True)
        self._journal = journal

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for secret in self._secrets:
            text = text.replace(secret, REDACTED)
        return with_journal_priority(text, record.levelno) if self._journal else text


def configure_storage_logging(secrets: Sequence[str], stream: TextIO | None = None) -> None:
    """Send INFO and above to stream, or to standard error, replacing any handlers set up before.

    Standard error is looked up when this is called, not when it is imported, so
    a test that captures it sees the lines.
    """
    target = sys.stderr if stream is None else stream
    handler = logging.StreamHandler(target)
    handler.setFormatter(_SecretRemovingFormatter(secrets, journal=writes_to_journal(target)))
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(logging.INFO)
