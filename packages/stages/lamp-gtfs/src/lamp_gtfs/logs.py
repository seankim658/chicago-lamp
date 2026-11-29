"""Log setup for the schedule archive, with its object storage keys removed from every line.

botocore logs requests only below INFO, but every line, its arguments and any
traceback still pass through key removal, as a backstop.
"""

import logging
from collections.abc import Sequence
from typing import TextIO

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
REDACTED = "REDACTED"


class _SecretRemovingFormatter(logging.Formatter):
    def __init__(self, secrets: Sequence[str]) -> None:
        super().__init__(FORMAT)
        self._secrets = sorted((secret for secret in secrets if secret), key=len, reverse=True)

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for secret in self._secrets:
            text = text.replace(secret, REDACTED)
        return text


def configure_logging(secrets: Sequence[str], stream: TextIO | None = None) -> None:
    """Send INFO and above to stream, or to standard error, replacing any handlers set up before."""
    handler = logging.StreamHandler(stream)
    handler.setFormatter(_SecretRemovingFormatter(secrets))
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(logging.INFO)
