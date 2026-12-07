from pathlib import Path

import pytest
from guide_rules import GuideTableError, RuleRow, check, read_rows

TABLE = """# Guide

## Every rule and number

Some words.

| Rule | Set in | Code |
| --- | --- | --- |
| **Buses** | | |
| A long wait starts a journey | [trips.py](../code/trips.py) | `WAIT_MINUTES = 30` |
| A stop is near | [crossings.py](../code/crossings.py) | `RADIUS_FEET = 100` |

## Known limits
"""


@pytest.fixture
def guide_folder(tmp_path: Path) -> Path:
    code = tmp_path / "code"
    code.mkdir()
    (code / "trips.py").write_text("# Minutes.\nWAIT_MINUTES = 30\n")
    (code / "crossings.py").write_text("def radius() -> int:\n    RADIUS_FEET = 100\n")
    docs = tmp_path / "docs"
    docs.mkdir()
    return docs


def test_rows_that_quote_code_are_read_and_group_rows_are_skipped() -> None:
    assert read_rows(TABLE) == [
        RuleRow("A long wait starts a journey", "../code/trips.py", "WAIT_MINUTES = 30"),
        RuleRow("A stop is near", "../code/crossings.py", "RADIUS_FEET = 100"),
    ]


def test_rows_matching_their_code_pass_even_when_the_line_is_indented(
    guide_folder: Path,
) -> None:
    assert check(read_rows(TABLE), guide_folder) == []


def test_a_changed_number_fails_naming_its_rule(guide_folder: Path) -> None:
    (guide_folder.parent / "code" / "trips.py").write_text("WAIT_MINUTES = 45\n")

    assert check(read_rows(TABLE), guide_folder) == [
        "'A long wait starts a journey': ../code/trips.py has no line `WAIT_MINUTES = 30`"
    ]


def test_a_quoted_line_only_part_of_a_longer_line_fails(guide_folder: Path) -> None:
    (guide_folder.parent / "code" / "trips.py").write_text("WAIT_MINUTES = 300\n")

    assert len(check(read_rows(TABLE), guide_folder)) == 1


def test_a_missing_file_fails(guide_folder: Path) -> None:
    (guide_folder.parent / "code" / "crossings.py").unlink()

    assert check(read_rows(TABLE), guide_folder) == [
        "'A stop is near': linked file ../code/crossings.py does not exist"
    ]


def test_a_guide_without_the_heading_is_refused() -> None:
    with pytest.raises(GuideTableError, match="no '## Every rule and number' heading"):
        read_rows("# Guide\n")


def test_a_row_without_a_link_is_refused() -> None:
    table = TABLE.replace("[trips.py](../code/trips.py)", "trips.py")

    with pytest.raises(GuideTableError, match="must link to one file"):
        read_rows(table)


def test_a_table_quoting_no_code_is_refused() -> None:
    table = "## Every rule and number\n\n| Rule | Set in | Code |\n| --- | --- | --- |\n"

    with pytest.raises(GuideTableError, match="quotes no code"):
        read_rows(table)
