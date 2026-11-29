import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from lamp_collector.gtfs_fetch_age import MAX_FETCH_AGE, gtfs_fetch_problem

NOW = datetime(2026, 11, 28, 23, 0, tzinfo=UTC)


def state_file(tmp_path: Path, age: timedelta) -> Path:
    path = tmp_path / "fetch-state.json"
    path.write_text("{}\n")
    written = (NOW - age).timestamp()
    os.utime(path, (written, written))
    return path


def test_a_recent_fetch_is_not_a_problem(tmp_path: Path) -> None:
    assert gtfs_fetch_problem(state_file(tmp_path, timedelta(hours=6)), NOW) is None


def test_a_fetch_exactly_at_the_limit_is_not_a_problem(tmp_path: Path) -> None:
    assert gtfs_fetch_problem(state_file(tmp_path, MAX_FETCH_AGE), NOW) is None


def test_an_old_fetch_names_when_it_last_succeeded(tmp_path: Path) -> None:
    path = state_file(tmp_path, MAX_FETCH_AGE + timedelta(minutes=1))

    assert (
        gtfs_fetch_problem(path, NOW) == "gtfs: no fetch has succeeded since 2026-11-27 22:59 UTC"
    )


def test_a_missing_state_file_is_a_problem(tmp_path: Path) -> None:
    path = tmp_path / "fetch-state.json"

    assert gtfs_fetch_problem(path, NOW) == (
        f"gtfs: no fetch has succeeded, since {path} does not exist"
    )


def test_a_state_file_that_cannot_be_read_is_a_problem(tmp_path: Path) -> None:
    path = tmp_path / "not-a-folder" / "fetch-state.json"
    (tmp_path / "not-a-folder").write_text("a file, not a folder")

    problem = gtfs_fetch_problem(path, NOW)

    assert problem is not None
    assert problem.startswith(f"gtfs: can't read {path}")
