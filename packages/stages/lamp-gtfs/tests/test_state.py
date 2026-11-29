from pathlib import Path

import pytest
from lamp_gtfs.download import Validators
from lamp_gtfs.state import STATE_FILE_NAME, FetchState, StateFile

STATE = FetchState("ab" * 32, Validators('"030b26e4071dd1:0"', "Tue, 10 Nov 2026 18:22:24 GMT"))


def test_a_saved_state_loads_back(tmp_path: Path) -> None:
    StateFile(tmp_path).save(STATE)

    assert StateFile(tmp_path).load() == STATE


def test_a_state_with_no_validators_loads_back(tmp_path: Path) -> None:
    state = FetchState("cd" * 32, Validators())
    StateFile(tmp_path).save(state)

    assert StateFile(tmp_path).load() == state


def test_no_file_means_no_state(tmp_path: Path) -> None:
    assert StateFile(tmp_path).load() is None


def test_an_unreadable_file_is_ignored_with_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / STATE_FILE_NAME).write_text('{"sha256": 5}')

    assert StateFile(tmp_path).load() is None
    assert "ignoring unreadable fetch state" in caplog.text


def test_saving_replaces_the_file_and_leaves_no_temporary_file(tmp_path: Path) -> None:
    state_file = StateFile(tmp_path)
    state_file.save(FetchState("cd" * 32, Validators()))

    state_file.save(STATE)

    assert [path.name for path in tmp_path.iterdir()] == [STATE_FILE_NAME]
    assert state_file.load() == STATE
