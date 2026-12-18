import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from lamp_collector.stage_age import (
    COMPACT_RUN,
    GTFS_FETCH,
    INFER_RUN,
    PUBLISH_RUN,
    stage_problem,
)

NOW = datetime(2026, 11, 28, 23, 0, tzinfo=UTC)


def state_file(tmp_path: Path, age: timedelta) -> Path:
    path = tmp_path / "fetch-state.json"
    path.write_text("{}\n")
    written = (NOW - age).timestamp()
    os.utime(path, (written, written))
    return path


def test_a_recent_fetch_is_not_a_problem(tmp_path: Path) -> None:
    assert stage_problem(GTFS_FETCH, state_file(tmp_path, timedelta(hours=6)), NOW) is None


def test_a_fetch_exactly_at_the_limit_is_not_a_problem(tmp_path: Path) -> None:
    assert stage_problem(GTFS_FETCH, state_file(tmp_path, GTFS_FETCH.max_age), NOW) is None


def test_an_old_fetch_names_when_it_last_succeeded(tmp_path: Path) -> None:
    path = state_file(tmp_path, GTFS_FETCH.max_age + timedelta(minutes=1))

    assert (
        stage_problem(GTFS_FETCH, path, NOW)
        == "gtfs: no fetch has succeeded since 2026-11-27 22:59 UTC"
    )


def test_a_missing_state_file_is_a_problem(tmp_path: Path) -> None:
    path = tmp_path / "fetch-state.json"

    assert stage_problem(GTFS_FETCH, path, NOW) == (
        f"gtfs: no fetch has succeeded, since {path} does not exist"
    )


def test_a_state_file_that_cannot_be_read_is_a_problem(tmp_path: Path) -> None:
    path = tmp_path / "not-a-folder" / "fetch-state.json"
    (tmp_path / "not-a-folder").write_text("a file, not a folder")

    problem = stage_problem(GTFS_FETCH, path, NOW)

    assert problem is not None
    assert problem.startswith(f"gtfs: can't read {path}")


def test_compaction_may_miss_its_nightly_time_by_two_hours(tmp_path: Path) -> None:
    on_time = state_file(tmp_path, timedelta(hours=26))
    assert stage_problem(COMPACT_RUN, on_time, NOW) is None

    late = state_file(tmp_path, timedelta(hours=26, minutes=1))
    assert stage_problem(COMPACT_RUN, late, NOW) == (
        "compact: no nightly run has succeeded since 2026-11-27 20:59 UTC"
    )


def test_publishing_may_miss_its_nightly_time_by_two_hours(tmp_path: Path) -> None:
    on_time = state_file(tmp_path, timedelta(hours=26))
    assert stage_problem(PUBLISH_RUN, on_time, NOW) is None

    late = state_file(tmp_path, timedelta(hours=26, minutes=1))
    assert stage_problem(PUBLISH_RUN, late, NOW) == (
        "publish: no nightly run has succeeded since 2026-11-27 20:59 UTC"
    )


def test_inference_may_miss_its_nightly_time_by_two_hours(tmp_path: Path) -> None:
    on_time = state_file(tmp_path, timedelta(hours=26))
    assert stage_problem(INFER_RUN, on_time, NOW) is None

    late = state_file(tmp_path, timedelta(hours=26, minutes=1))
    assert stage_problem(INFER_RUN, late, NOW) == (
        "infer: no nightly run has succeeded since 2026-11-27 20:59 UTC"
    )
