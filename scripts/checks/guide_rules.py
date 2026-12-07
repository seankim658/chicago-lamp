"""Check that every row of the guide's rule table still matches the code it quotes.

Each row of the table under the guide's "Every rule and number" heading names a
rule in plain words, links to the file that sets it, and quotes one line of
that file in backticks. Links point at the repository's main branch on GitHub,
so they work wherever the guide is read, and are checked against the same path
in this checkout. The quoted line must still be a line of the linked file,
ignoring indentation, so a number changed in the code fails here until its row
is changed too. A row that only names a group of rules has no link.
"""

import re
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GUIDE = REPO_ROOT / "site" / "src" / "content" / "guide.md"
TABLE_HEADING = "## Every rule and number"
REPO_URL = "https://github.com/seankim658/chicago-lamp/blob/main/"

_LINK = re.compile(r"^\[[^\]]+\]\(([^)#]+)\)$")
_CODE = re.compile(r"^`(.+)`$")


class GuideTableError(ValueError):
    """The guide's rule table is missing or can't be read."""


@dataclass(frozen=True)
class RuleRow:
    rule: str
    path: str
    code: str


def read_rows(guide: str) -> list[RuleRow]:
    """The table's rows that quote code, in order."""
    rows: list[RuleRow] = []
    for cells in _table_cells(guide):
        row = _rule_row(cells)
        if row is not None:
            rows.append(row)
    if not rows:
        raise GuideTableError(f"the table under {TABLE_HEADING!r} quotes no code")
    return rows


def check(rows: list[RuleRow], repo_root: Path) -> list[str]:
    """Return one message per row whose quoted line is not in its linked file."""
    problems: list[str] = []
    for row in rows:
        path = repo_root / row.path
        if not path.is_file():
            problems.append(f"{row.rule!r}: linked file {row.path} does not exist")
        elif row.code not in _stripped_lines(path):
            problems.append(f"{row.rule!r}: {row.path} has no line `{row.code}`")
    return problems


def _table_cells(guide: str) -> list[list[str]]:
    """The cells of each body row of the first table after the heading."""
    lines = guide.splitlines()
    if TABLE_HEADING not in lines:
        raise GuideTableError(f"the guide has no {TABLE_HEADING!r} heading")
    after = lines[lines.index(TABLE_HEADING) + 1 :]
    table = _first_table(after)
    # The first two lines are the header and the line under it.
    return [_cells(line) for line in table[2:]]


def _first_table(lines: list[str]) -> list[str]:
    start = next((index for index, line in enumerate(lines) if line.startswith("|")), None)
    if start is None:
        raise GuideTableError(f"no table follows {TABLE_HEADING!r}")
    table: list[str] = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        table.append(line)
    return table


def _cells(line: str) -> list[str]:
    # A quoted line can't hold a "|", since Markdown would read it as a new cell.
    return [cell.strip() for cell in line.strip()[1:-1].split("|")]


def _rule_row(cells: list[str]) -> RuleRow | None:
    """The row's rule, link and code, or None for a row that names a group."""
    if len(cells) != 3:
        raise GuideTableError(f"a rule row must have 3 cells, got {len(cells)} in {cells!r}")
    rule, link_cell, code_cell = cells
    if not link_cell and not code_cell:
        return None
    link, code = _LINK.match(link_cell), _CODE.match(code_cell)
    if link is None or code is None:
        raise GuideTableError(
            f"row {rule!r} must link to one file and quote one line in backticks, "
            f"got {link_cell!r} and {code_cell!r}"
        )
    return RuleRow(rule, _repo_path(rule, link.group(1)), code.group(1))


def _repo_path(rule: str, url: str) -> str:
    """The repository path a link names, which must sit under REPO_URL."""
    path = url.removeprefix(REPO_URL)
    if path == url or not path or ".." in Path(path).parts:
        raise GuideTableError(f"row {rule!r} must link to a file under {REPO_URL}, got {url!r}")
    return path


def _stripped_lines(path: Path) -> set[str]:
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines()}


def main() -> int:
    try:
        rows = read_rows(GUIDE.read_text(encoding="utf-8"))
    except GuideTableError as error:
        sys.stderr.write(f"{GUIDE.relative_to(REPO_ROOT)}: {error}\n")
        return 2
    problems = check(rows, REPO_ROOT)
    for problem in problems:
        sys.stdout.write(f"{problem}\n")
    if problems:
        return 1
    sys.stdout.write(f"{len(rows)} rules in the guide match the code they quote\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
