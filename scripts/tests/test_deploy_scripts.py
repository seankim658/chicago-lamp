import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REBUILD = REPO_ROOT / "deploy" / "rebuild.sh"
RUN = REPO_ROOT / "deploy" / "run.sh"
BASH = shutil.which("bash") or "/bin/bash"


def bash(script: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [BASH, "-c", script, "bash", *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


def expand(*arguments: str) -> subprocess.CompletedProcess[str]:
    return bash(f'source "{REBUILD}"; expand_dates "$@"', *arguments)


def test_expand_dates_lists_a_range_across_a_month_end() -> None:
    result = expand("2026-11-29..2026-12-02")

    assert result.returncode == 0
    assert result.stdout.split() == ["2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02"]


def test_expand_dates_keeps_single_dates_and_ranges_in_order() -> None:
    result = expand("2026-12-18", "2026-12-01..2026-12-02")

    assert result.stdout.split() == ["2026-12-18", "2026-12-01", "2026-12-02"]


def test_expand_dates_crosses_a_year_end() -> None:
    result = expand("2026-12-31..2027-01-01")

    assert result.stdout.split() == ["2026-12-31", "2027-01-01"]


def test_expand_dates_counts_february_29_only_in_leap_years() -> None:
    assert expand("2028-02-28..2028-03-01").stdout.split() == [
        "2028-02-28",
        "2028-02-29",
        "2028-03-01",
    ]
    assert expand("2100-02-29").returncode == 1
    assert expand("2000-02-29").returncode == 0


def test_expand_dates_rejects_a_date_that_does_not_exist() -> None:
    result = expand("2026-02-30")

    assert result.returncode == 1
    assert "'2026-02-30'" in result.stderr


def test_expand_dates_rejects_a_range_that_runs_backwards() -> None:
    result = expand("2026-12-05..2026-12-01")

    assert result.returncode == 1
    assert "start on or before its end" in result.stderr


def test_rebuild_without_dates_names_its_usage() -> None:
    result = bash(f'bash "{REBUILD}" --from infer')

    assert result.returncode == 1
    assert "name the dates to rebuild" in result.stderr


def test_rebuild_from_an_unknown_stage_fails_before_anything_runs() -> None:
    result = bash(f'bash "{REBUILD}" --from gtfs 2026-12-01')

    assert result.returncode == 1
    assert "--from must name compact, infer or publish, got 'gtfs'" in result.stderr


def test_rebuild_with_a_bad_date_among_good_ones_starts_nothing() -> None:
    result = bash(f'bash "{REBUILD}" 2026-12-01 2026-13-01')

    assert result.returncode == 1
    assert "got '2026-13-01'" in result.stderr
    assert result.stdout == ""


def test_stages_from_infer_skips_compaction() -> None:
    result = bash(f'source "{REBUILD}"; stages_from infer')

    assert result.stdout.split() == ["infer", "publish"]


def test_run_rejects_a_stage_without_a_batch_service() -> None:
    result = bash(f'bash "{RUN}" collector run')

    assert result.returncode == 1
    assert "got 'collector'" in result.stderr


def test_run_needs_a_command_after_the_stage() -> None:
    result = bash(f'bash "{RUN}" publish')

    assert result.returncode == 1
    assert "name a stage and its command" in result.stderr
