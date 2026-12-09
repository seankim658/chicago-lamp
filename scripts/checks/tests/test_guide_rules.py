from pathlib import Path

import pytest
from guide_rules import REPO_URL, GuideTableError, RuleRow, check, read_rows

TABLE = f"""# Guide

## Every rule and number

Some words.

| Rule | Set in | Code |
| --- | --- | --- |
| **Buses** | | |
| A long wait starts a journey | [trips.py]({REPO_URL}code/trips.py) | `WAIT_MINUTES = 30` |
| A stop is near | [crossings.py]({REPO_URL}code/crossings.py) | `RADIUS_FEET = 100` |

## Known limits
"""


@pytest.fixture
def repo_root(tmp_path: Path) -> Path:
    code = tmp_path / "code"
    code.mkdir()
    (code / "trips.py").write_text("# Minutes.\nWAIT_MINUTES = 30\n")
    (code / "crossings.py").write_text("def radius() -> int:\n    RADIUS_FEET = 100\n")
    return tmp_path


def test_rows_that_quote_code_are_read_and_group_rows_are_skipped() -> None:
    assert read_rows(TABLE) == [
        RuleRow("A long wait starts a journey", "code/trips.py", "WAIT_MINUTES = 30"),
        RuleRow("A stop is near", "code/crossings.py", "RADIUS_FEET = 100"),
    ]


def test_rows_matching_their_code_pass_even_when_the_line_is_indented(
    repo_root: Path,
) -> None:
    assert check(read_rows(TABLE), repo_root) == []


def test_a_changed_number_fails_naming_its_rule(repo_root: Path) -> None:
    (repo_root / "code" / "trips.py").write_text("WAIT_MINUTES = 45\n")

    assert check(read_rows(TABLE), repo_root) == [
        "'A long wait starts a journey': code/trips.py has no line `WAIT_MINUTES = 30`"
    ]


def test_a_quoted_line_only_part_of_a_longer_line_fails(repo_root: Path) -> None:
    (repo_root / "code" / "trips.py").write_text("WAIT_MINUTES = 300\n")

    assert len(check(read_rows(TABLE), repo_root)) == 1


def test_a_missing_file_fails(repo_root: Path) -> None:
    (repo_root / "code" / "crossings.py").unlink()

    assert check(read_rows(TABLE), repo_root) == [
        "'A stop is near': linked file code/crossings.py does not exist"
    ]


def test_a_guide_without_the_heading_is_refused() -> None:
    with pytest.raises(GuideTableError, match="no '## Every rule and number' heading"):
        read_rows("# Guide\n")


def test_a_row_without_a_link_is_refused() -> None:
    table = TABLE.replace(f"[trips.py]({REPO_URL}code/trips.py)", "trips.py")

    with pytest.raises(GuideTableError, match="must link to one file"):
        read_rows(table)


def test_a_table_quoting_no_code_is_refused() -> None:
    table = "## Every rule and number\n\n| Rule | Set in | Code |\n| --- | --- | --- |\n"

    with pytest.raises(GuideTableError, match="quotes no code"):
        read_rows(table)


@pytest.mark.parametrize(
    "link",
    [
        "../code/trips.py",
        "https://github.com/someone-else/chicago-lamp/blob/main/code/trips.py",
        f"{REPO_URL}../code/trips.py",
        REPO_URL,
    ],
)
def test_a_link_outside_the_repository_on_github_is_refused(link: str) -> None:
    table = TABLE.replace(f"{REPO_URL}code/trips.py", link)

    with pytest.raises(GuideTableError, match="must link to a file under"):
        read_rows(table)
