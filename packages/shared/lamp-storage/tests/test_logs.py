import io
import logging
import os
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

import pytest
from lamp_storage import configure_storage_logging, with_journal_priority, writes_to_journal

STORAGE_KEY = "uploader-secret-access-key-0123456789"


@pytest.fixture
def restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    saved_handlers, saved_level = list(root.handlers), root.level
    yield
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)


@pytest.mark.usefixtures("restore_root_logger")
def test_every_secret_is_removed_from_log_lines() -> None:
    stream = io.StringIO()
    configure_storage_logging((STORAGE_KEY,), stream)

    logging.getLogger("lamp_stage.upload").error("signing with %s failed", STORAGE_KEY)

    assert STORAGE_KEY not in stream.getvalue()
    assert "signing with REDACTED failed" in stream.getvalue()


@pytest.mark.usefixtures("restore_root_logger")
def test_info_lines_are_written_and_debug_lines_are_not() -> None:
    stream = io.StringIO()
    configure_storage_logging((STORAGE_KEY,), stream)

    logging.getLogger("lamp_stage.upload").info("uploaded 3")
    logging.getLogger("botocore").debug("request headers")

    assert "uploaded 3" in stream.getvalue()
    assert "request headers" not in stream.getvalue()


@pytest.mark.usefixtures("restore_root_logger")
def test_a_secret_inside_a_longer_one_does_not_leave_part_of_the_longer_one() -> None:
    stream = io.StringIO()
    configure_storage_logging(("key", STORAGE_KEY), stream)

    logging.getLogger("lamp_stage.upload").error("sent %s", STORAGE_KEY)

    assert "sent REDACTED" in stream.getvalue()


@pytest.mark.usefixtures("restore_root_logger")
def test_lines_go_to_standard_error_when_no_stream_is_given(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_storage_logging((STORAGE_KEY,))

    logging.getLogger("lamp_stage.upload").info("uploaded 3")

    assert "uploaded 3" in capsys.readouterr().err


@pytest.fixture
def journal_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TextIO]:
    """Open a file and name it in JOURNAL_STREAM, as systemd names a service's journal stream."""
    with (tmp_path / "journal").open("w+") as stream:
        info = os.fstat(stream.fileno())
        monkeypatch.setenv("JOURNAL_STREAM", f"{info.st_dev}:{info.st_ino}")
        yield stream


@pytest.mark.parametrize(
    ("level", "priority"),
    [
        (logging.CRITICAL, 2),
        (logging.ERROR, 3),
        (logging.WARNING, 4),
        (logging.INFO, 6),
        (logging.DEBUG, 7),
    ],
)
def test_each_level_has_its_syslog_priority(level: int, priority: int) -> None:
    assert with_journal_priority("polled", level) == f"<{priority}>polled"


def test_a_level_without_a_syslog_priority_is_stored_as_info() -> None:
    assert with_journal_priority("polled", logging.WARNING + 5) == "<6>polled"


def test_the_stream_systemd_names_is_the_journal(journal_file: TextIO) -> None:
    assert writes_to_journal(journal_file)


def test_a_stream_systemd_does_not_name_is_not_the_journal(
    journal_file: TextIO, tmp_path: Path
) -> None:
    with (tmp_path / "terminal").open("w") as other:
        assert not writes_to_journal(other)


def test_no_stream_is_the_journal_without_journal_stream(
    journal_file: TextIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("JOURNAL_STREAM")

    assert not writes_to_journal(journal_file)


def test_an_in_memory_stream_is_not_the_journal(journal_file: TextIO) -> None:
    assert not writes_to_journal(io.StringIO())


@pytest.mark.usefixtures("restore_root_logger")
def test_every_journal_line_of_a_traceback_has_its_priority_and_no_secret(
    journal_file: TextIO,
) -> None:
    configure_storage_logging((STORAGE_KEY,), journal_file)

    try:
        raise RuntimeError(f"signing with {STORAGE_KEY} failed")
    except RuntimeError:
        logging.getLogger("lamp_stage.upload").exception("upload failed")

    journal_file.seek(0)
    lines = journal_file.read().splitlines()
    assert len(lines) > 2
    assert all(line.startswith("<3>") for line in lines)
    assert "<3>RuntimeError: signing with REDACTED failed" in lines
    assert not any(STORAGE_KEY in line for line in lines)


@pytest.mark.usefixtures("restore_root_logger")
def test_lines_outside_the_journal_have_no_priority(journal_file: TextIO) -> None:
    stream = io.StringIO()
    configure_storage_logging((STORAGE_KEY,), stream)

    logging.getLogger("lamp_stage.upload").warning("retrying")

    assert not stream.getvalue().startswith("<")
