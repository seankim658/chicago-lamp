import fcntl
import logging
import re
import threading
from pathlib import Path

import pytest
from lamp_batch import BatchLockError, batch_lock, run_locked


def held_elsewhere(path: Path) -> bool:
    """Whether the lock is held, by trying to take it through a second open file."""
    with path.open("a", encoding="utf-8") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def test_the_lock_is_held_for_the_body_and_released_after(tmp_path: Path) -> None:
    path = tmp_path / "batch.lock"

    with batch_lock(path):
        assert held_elsewhere(path)

    assert not held_elsewhere(path)


def test_the_lock_is_released_when_the_body_raises(tmp_path: Path) -> None:
    path = tmp_path / "batch.lock"

    with pytest.raises(RuntimeError, match="failed run"), batch_lock(path):
        raise RuntimeError("failed run")

    assert not held_elsewhere(path)


def test_a_run_waits_for_the_holder_and_logs_how_long(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    path = tmp_path / "batch.lock"
    holder = path.open("a", encoding="utf-8")
    fcntl.flock(holder, fcntl.LOCK_EX)
    ticks = iter([100.0, 142.0])
    entered = threading.Event()

    def run() -> None:
        with batch_lock(path, clock=lambda: next(ticks)):
            entered.set()

    waiting = threading.Thread(target=run)
    waiting.start()
    assert not entered.wait(timeout=0.5)
    holder.close()
    waiting.join(timeout=5)

    assert entered.is_set()
    assert f"waiting for the batch lock {path}, which another batch run holds" in caplog.text
    assert f"waited 42 s for the batch lock {path}" in caplog.text


def test_a_free_lock_is_taken_without_a_wait_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    with batch_lock(tmp_path / "batch.lock"):
        pass

    assert "batch lock" not in caplog.text


def test_no_lock_file_means_no_lock(tmp_path: Path) -> None:
    with batch_lock(None):
        assert list(tmp_path.iterdir()) == []


def test_a_lock_file_in_a_missing_folder_raises_naming_it(tmp_path: Path) -> None:
    path = tmp_path / "missing" / "batch.lock"

    expected = f"can't open the batch lock {path}: No such file"
    with pytest.raises(BatchLockError, match=expected), batch_lock(path):
        pass


def test_a_locked_run_returns_its_exit_code_and_holds_the_lock(tmp_path: Path) -> None:
    path = tmp_path / "batch.lock"
    held: list[bool] = []

    def run() -> int:
        held.append(held_elsewhere(path))
        return 1

    assert run_locked(path, run, unusable_lock=2) == 1
    assert held == [True]


def test_a_run_whose_lock_cannot_be_opened_never_starts(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "missing" / "batch.lock"
    started: list[bool] = []

    def run() -> int:
        started.append(True)
        return 0

    assert run_locked(path, run, unusable_lock=2) == 2
    assert started == []
    assert f"can't open the batch lock {path}" in caplog.text


@pytest.mark.parametrize("code", [0, 1])
def test_a_locked_run_logs_the_most_memory_it_held_whatever_its_exit_code(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, code: int
) -> None:
    caplog.set_level(logging.INFO)

    assert run_locked(tmp_path / "batch.lock", lambda: code, unusable_lock=2) == code

    peak = re.search(r"held at most (\d+) MB of memory", caplog.text)
    assert peak is not None
    assert int(peak.group(1)) > 0


def test_a_run_whose_lock_cannot_be_opened_logs_no_memory(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    assert run_locked(tmp_path / "missing" / "batch.lock", lambda: 0, unusable_lock=2) == 2

    assert "held at most" not in caplog.text
