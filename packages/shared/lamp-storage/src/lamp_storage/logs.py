"""Log setup for a process that holds object storage keys, with the keys removed from every line.

botocore logs requests only below INFO, but every line, its arguments and any
traceback still pass through key removal, as a backstop.
"""

import logging
from collections.abc import Sequence
from typing import TextIO

FORMAT = "%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s"
REDACTED = "REDACTED"


class _SecretRemovingFormatter(logging.Formatter):
    def __init__(self, secrets: Sequence[str]) -> None:
        super().__init__(FORMAT)
        # Longest first, so a secret that contains another is removed whole.
        self._secrets = sorted((secret for secret in secrets if secret), key=len, reverse=True)

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for secret in self._secrets:
            text = text.replace(secret, REDACTED)
        return text


def configure_storage_logging(secrets: Sequence[str], stream: TextIO | None = None) -> None:
    """Send INFO and above to stream, or to standard error, replacing any handlers set up before.

    Standard error is looked up when this is called, not when it is imported, so
    a test that captures it sees the lines.
    """
    handler = logging.StreamHandler(stream)
    handler.setFormatter(_SecretRemovingFormatter(secrets))
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(logging.INFO)
