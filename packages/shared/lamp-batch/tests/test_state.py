import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from lamp_batch import record_success

DAYS = [date(2026, 11, 26), date(2026, 11, 27)]
FINISHED = datetime(2026, 11, 29, 9, 40, tzinfo=UTC)


def test_the_record_names_the_dates_and_when_the_run_finished(tmp_path: Path) -> None:
    path = tmp_path / "run-state.json"

    record_success(path, DAYS, FINISHED)

    assert json.loads(path.read_text()) == {
        "dates": ["2026-11-26", "2026-11-27"],
        "finished_utc": "2026-11-29T09:40:00+00:00",
    }


def test_a_new_record_replaces_the_earlier_one(tmp_path: Path) -> None:
    path = tmp_path / "run-state.json"
    path.write_text("earlier\n")

    record_success(path, DAYS, FINISHED)

    assert json.loads(path.read_text())["dates"] == ["2026-11-26", "2026-11-27"]
    assert [each.name for each in tmp_path.iterdir()] == ["run-state.json"]


def test_a_record_that_cannot_be_written_leaves_the_earlier_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "run-state.json"
    path.write_text("earlier\n")

    def refuse(self: Path, target: Path) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", refuse)

    with pytest.raises(OSError, match="disk full"):
        record_success(path, DAYS, FINISHED)

    assert path.read_text() == "earlier\n"
    assert [each.name for each in tmp_path.iterdir()] == ["run-state.json"]


def test_a_missing_folder_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        record_success(tmp_path / "missing" / "run-state.json", DAYS, FINISHED)
