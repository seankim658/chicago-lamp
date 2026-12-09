"""The station check: observers' platform timings against rail events and their windows.

An observation matches the timed event at its platform, on its route when it
names one, whose arrival is nearest, within MATCH_LIMIT. It passes when it
falls within that event's arrival window widened by WINDOW_MARGIN each side.
With no timed event that near, it is put down to an untimed event at the
platform when that event's trip has timed arrivals either side of the
observed moment, since the train may be the one inference saw but couldn't
time. An event with a time but no window is reported apart, since events and
windows are written as separate files.

The check passes once enough observations at enough stations match timed
arrivals and enough of them fall within their windows.
"""

import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from .observations import Observation

MATCH_LIMIT = timedelta(minutes=5)
WINDOW_MARGIN = timedelta(seconds=5)

# The check passes once this many observations at this many stations match
# timed arrivals, and this share of them fall within their windows.
MIN_TIMED_MATCHES = 30
MIN_STATIONS = 2
MIN_PASSED_PERCENT = 90


class Outcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NO_MATCH = "no_match"
    UNTIMED = "untimed"
    NO_WINDOW = "no_window"


@dataclass(frozen=True)
class RailEvent:
    trip_key: str
    stop_sequence: int
    stop_id: str | None
    parent_station: str | None
    route_id: str | None
    arrival_dt: datetime | None


@dataclass(frozen=True)
class ArrivalWindow:
    last_before: datetime | None
    first_after: datetime | None


# Windows are found by the trip_key and stop_sequence of their event.
type WindowKey = tuple[str, int]


@dataclass(frozen=True)
class CheckedObservation:
    observation: Observation
    outcome: Outcome
    # The matched event, or the untimed event it was put down to.
    event: RailEvent | None

    @property
    def difference(self) -> timedelta | None:
        """The observed moment less the matched event's arrival, when the event has one."""
        if self.event is None or self.event.arrival_dt is None:
            return None
        return self.observation.observed_at - self.event.arrival_dt


@dataclass(frozen=True)
class CheckSummary:
    counts: Mapping[Outcome, int]
    # Of the size of each difference, over every observation matched to a timed event.
    median_difference: timedelta | None
    p90_difference: timedelta | None


def check_observations(
    observations: Iterable[Observation],
    events: Iterable[RailEvent],
    windows: Mapping[WindowKey, ArrivalWindow],
) -> list[CheckedObservation]:
    index = _EventIndex(events)
    return [_check(observation, index, windows) for observation in observations]


def summarize(checked: Sequence[CheckedObservation]) -> CheckSummary:
    counts = dict.fromkeys(Outcome, 0)
    for item in checked:
        counts[item.outcome] += 1
    sizes = [
        abs(item.difference).total_seconds() for item in checked if item.difference is not None
    ]
    if not sizes:
        return CheckSummary(counts, None, None)
    median = timedelta(seconds=statistics.median(sizes))
    return CheckSummary(counts, median, timedelta(seconds=_p90(sizes)))


@dataclass(frozen=True)
class Verdict:
    # Observations matched to timed arrivals, whether or not their window was found.
    timed_matches: int
    passed: int
    # Distinct stations among the timed matches.
    stations: int

    @property
    def passes(self) -> bool:
        return (
            self.timed_matches >= MIN_TIMED_MATCHES
            and self.stations >= MIN_STATIONS
            and 100 * self.passed >= MIN_PASSED_PERCENT * self.timed_matches
        )


def judge(checked: Sequence[CheckedObservation]) -> Verdict:
    """Whether the check passes. A match whose window is missing counts as not passing."""
    timed = [item for item in checked if item.difference is not None]
    passed = sum(1 for item in timed if item.outcome is Outcome.PASSED)
    stations = {item.event.parent_station for item in timed if item.event is not None}
    stations.discard(None)
    return Verdict(len(timed), passed, len(stations))


def _p90(sizes: Sequence[float]) -> float:
    if len(sizes) == 1:
        return sizes[0]
    return statistics.quantiles(sizes, n=10, method="inclusive")[8]


def _check(
    observation: Observation, index: "_EventIndex", windows: Mapping[WindowKey, ArrivalWindow]
) -> CheckedObservation:
    timed = index.nearest_timed(observation)
    if timed is None:
        untimed = index.bracketing_untimed(observation)
        outcome = Outcome.NO_MATCH if untimed is None else Outcome.UNTIMED
        return CheckedObservation(observation, outcome, untimed)
    window = windows.get((timed.trip_key, timed.stop_sequence))
    return CheckedObservation(observation, _judge(observation.observed_at, window), timed)


def _judge(moment: datetime, window: ArrivalWindow | None) -> Outcome:
    if window is None or window.last_before is None or window.first_after is None:
        return Outcome.NO_WINDOW
    start = window.last_before - WINDOW_MARGIN
    end = window.first_after + WINDOW_MARGIN
    return Outcome.PASSED if start <= moment <= end else Outcome.FAILED


class _EventIndex:
    def __init__(self, events: Iterable[RailEvent]) -> None:
        self._at_platform: dict[str, list[RailEvent]] = defaultdict(list)
        self._by_trip: dict[str, list[RailEvent]] = defaultdict(list)
        for event in events:
            if event.stop_id is not None:
                self._at_platform[event.stop_id].append(event)
            self._by_trip[event.trip_key].append(event)
        for trip in self._by_trip.values():
            trip.sort(key=lambda event: event.stop_sequence)

    def nearest_timed(self, observation: Observation) -> RailEvent | None:
        # Each timed candidate within the limit, by its gap, then in trip_key order on a tie.
        near: list[tuple[timedelta, str, int, RailEvent]] = []
        for event in self._candidates(observation):
            if event.arrival_dt is None:
                continue
            gap = abs(event.arrival_dt - observation.observed_at)
            if gap <= MATCH_LIMIT:
                near.append((gap, event.trip_key, event.stop_sequence, event))
        nearest = min(near, key=lambda entry: entry[:3], default=None)
        return None if nearest is None else nearest[3]

    def bracketing_untimed(self, observation: Observation) -> RailEvent | None:
        moment = observation.observed_at
        bracketing = [
            event
            for event in self._candidates(observation)
            if event.arrival_dt is None and self._brackets(event, moment)
        ]
        return min(
            bracketing, key=lambda event: (event.trip_key, event.stop_sequence), default=None
        )

    def _candidates(self, observation: Observation) -> list[RailEvent]:
        return [
            event
            for event in self._at_platform.get(observation.stop_id, [])
            if observation.route_id is None or event.route_id == observation.route_id
        ]

    def _brackets(self, event: RailEvent, moment: datetime) -> bool:
        trip = self._by_trip[event.trip_key]
        before = [e.arrival_dt for e in trip if e.stop_sequence < event.stop_sequence]
        after = [e.arrival_dt for e in trip if e.stop_sequence > event.stop_sequence]
        last_before = max((time for time in before if time is not None), default=None)
        first_after = min((time for time in after if time is not None), default=None)
        if last_before is None or first_after is None:
            return False
        return last_before <= moment <= first_after
