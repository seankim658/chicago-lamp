"""The rules every event file must keep before it is stored.

Each trip's times must not go back as its stops go on. Two times may be equal,
since two stops passed between the same two pings can round to the same
second. A stop without times is skipped, so the stops on either side of it are
compared with each other.
"""

from dataclasses import dataclass
from pathlib import Path

import duckdb
from lamp_duck import quote

# How many of a rule's breaking rows an error names.
EXAMPLES = 3


@dataclass(frozen=True)
class Invariant:
    rule: str
    # What a row that breaks the rule looks like, over the columns of _CHECKED.
    broken_when: str


INVARIANTS = (
    Invariant("arrival is not after departure", "arrival_dt > departure_dt"),
    Invariant(
        "times don't go back as stops go on",
        # A repeated stop number is its own rule, and its copies have no order.
        "copies = 1 AND coalesce(arrival_dt, departure_dt) < latest_before",
    ),
    Invariant("travel time is not below 0", "travel_time_seconds < 0"),
    Invariant("each trip_key and stop_sequence appears once", "copies > 1"),
)


@dataclass(frozen=True)
class Broken:
    rule: str
    rows: int
    examples: tuple[str, ...]

    def __str__(self) -> str:
        rows = "1 row" if self.rows == 1 else f"{self.rows} rows"
        return f"{self.rule}, broken by {rows} such as {', '.join(self.examples)}"


class BrokenInvariantError(ValueError):
    """An event file breaks one or more of the rules it must keep."""

    def __init__(self, broken: tuple[Broken, ...]) -> None:
        self.broken = broken
        noun = "rule" if len(broken) == 1 else "rules"
        rules = "; ".join(str(each) for each in broken)
        super().__init__(f"the events break {len(broken)} event {noun}: {rules}")


def check_events(connection: duckdb.DuckDBPyConnection, path: Path) -> None:
    """Raise BrokenInvariantError when the event file at path breaks any rule."""
    connection.execute(_CHECKED.format(source=quote(str(path))))
    try:
        broken = tuple(
            found for invariant in INVARIANTS if (found := _broken(connection, invariant))
        )
    finally:
        connection.execute(f"DROP TABLE {_CHECKED_TABLE}")
    if broken:
        raise BrokenInvariantError(broken)


def _broken(connection: duckdb.DuckDBPyConnection, invariant: Invariant) -> Broken | None:
    # The table name and conditions are constants, so nothing is injected.
    where = f"FROM {_CHECKED_TABLE} WHERE {invariant.broken_when}"
    row = connection.execute(f"SELECT count(*) {where}").fetchone()
    if row is None:
        raise duckdb.Error(f"DuckDB returned no count of events where {invariant.broken_when}")
    rows: int = row[0]
    if rows == 0:
        return None
    examples = connection.execute(
        f"SELECT trip_key || ' stop ' || stop_sequence {where} "
        f"ORDER BY trip_key, stop_sequence LIMIT {EXAMPLES}"
    ).fetchall()
    return Broken(invariant.rule, rows, tuple(example for (example,) in examples))


_CHECKED_TABLE = "checked_events"

# Each event with the latest time of its trip's earlier stops, and how many
# events share its trip_key and stop_sequence. The source is a quoted literal.
_CHECKED = f"""
CREATE TEMP TABLE {_CHECKED_TABLE} AS
SELECT trip_key, stop_sequence, arrival_dt, departure_dt, travel_time_seconds,
    max(greatest(arrival_dt, departure_dt)) OVER (
        PARTITION BY trip_key ORDER BY stop_sequence
        ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
    ) AS latest_before,
    count(*) OVER (PARTITION BY trip_key, stop_sequence) AS copies
FROM read_parquet({{source}})
"""  # noqa: S608
