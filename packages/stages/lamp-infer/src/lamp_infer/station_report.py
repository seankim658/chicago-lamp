"""The station check's report, as labelled lines of plain text for the terminal."""

from collections.abc import Sequence
from datetime import date, timedelta

from .observations import Observations
from .station_check import (
    MIN_PASSED_PERCENT,
    MIN_STATIONS,
    MIN_TIMED_MATCHES,
    CheckedObservation,
    Outcome,
    judge,
    summarize,
)

_LABELS = {
    Outcome.PASSED: "Passed",
    Outcome.FAILED: "Failed",
    Outcome.NO_MATCH: "Matched no event",
    Outcome.UNTIMED: "Matched an untimed event",
    Outcome.NO_WINDOW: "Matched an event with no window",
}
_WIDTH = 34


def station_report(
    read: Observations, days: Sequence[date], checked: Sequence[CheckedObservation]
) -> str:
    summary = summarize(checked)
    verdict = judge(checked)
    blocks = [
        [
            _line("Observations read", len(read.observations)),
            _line("Repeated rows left out", read.repeated),
            _line("Service dates read", ", ".join(day.isoformat() for day in days) or "none"),
            _line("Longest wait after a clock check", _longest_wait(read)),
        ],
        [_line(_LABELS[outcome], summary.counts[outcome]) for outcome in Outcome],
        [
            _line("Median difference", _seconds(summary.median_difference)),
            _line("90th percentile difference", _seconds(summary.p90_difference)),
        ],
        [
            _line("Timed matches", verdict.timed_matches),
            _line("Stations among them", verdict.stations),
            _line("Within their windows", verdict.passed),
            _conclusion(verdict.passes),
        ],
    ]
    return "\n\n".join("\n".join(block) for block in blocks) + "\n"


def _line(label: str, value: object) -> str:
    return f"{label:<{_WIDTH}}{value}"


def _longest_wait(read: Observations) -> str:
    """The longest time from a clock check to a tap, which shows how stale a correction got."""
    waits = [o.observed_at - o.clock_checked_at for o in read.observations]
    if not waits:
        return "none"
    hours, remainder = divmod(int(max(waits).total_seconds()), 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours} h {minutes} min {seconds} s" if hours else f"{minutes} min {seconds} s"


def _seconds(size: timedelta | None) -> str:
    return "none" if size is None else f"{size.total_seconds():.1f} s"


def _conclusion(passes: bool) -> str:
    needs = (
        f"It needs {MIN_TIMED_MATCHES} timed matches at {MIN_STATIONS} stations, "
        f"with {MIN_PASSED_PERCENT} percent within their windows."
    )
    return f"The check passes. {needs}" if passes else f"The check does not pass yet. {needs}"
