from datetime import UTC, datetime, timedelta

from lamp_infer.observations import Observation
from lamp_infer.station_check import (
    ArrivalWindow,
    CheckedObservation,
    Outcome,
    RailEvent,
    WindowKey,
    check_observations,
    judge,
    summarize,
)

NOON = datetime(2026, 12, 8, 18, 0, tzinfo=UTC)
PLATFORM = "30074"
OTHER_PLATFORM = "30075"


def _at(seconds: float) -> datetime:
    return NOON + timedelta(seconds=seconds)


def _observation(seconds: float, route_id: str | None = None, number: int = 1) -> Observation:
    return Observation(
        observation_id=f"00000000-0000-4000-8000-{number:012d}",
        stop_id=PLATFORM,
        route_id=route_id,
        observed_at=_at(seconds),
        clock_offset_ms=0,
        clock_checked_at=_at(seconds - 60),
    )


def _event(
    trip_key: str,
    stop_sequence: int,
    seconds: float | None,
    stop_id: str = PLATFORM,
    route_id: str = "Brn",
    parent_station: str = "40380",
) -> RailEvent:
    arrival = None if seconds is None else _at(seconds)
    return RailEvent(trip_key, stop_sequence, stop_id, parent_station, route_id, arrival)


def _window(start: float, end: float) -> ArrivalWindow:
    return ArrivalWindow(_at(start), _at(end))


def _check_one(
    observation: Observation,
    events: list[RailEvent],
    windows: dict[WindowKey, ArrivalWindow] | None = None,
) -> CheckedObservation:
    return check_observations([observation], events, windows or {})[0]


def test_an_observation_inside_its_events_window_passes() -> None:
    checked = _check_one(_observation(25), [_event("a", 3, 30)], {("a", 3): _window(0, 60)})

    assert checked.outcome is Outcome.PASSED
    assert checked.difference == timedelta(seconds=-5)


def test_the_window_is_widened_by_5_seconds_each_side() -> None:
    windows = {("a", 3): _window(0, 60)}
    events = [_event("a", 3, 30)]

    assert _check_one(_observation(-5), events, windows).outcome is Outcome.PASSED
    assert _check_one(_observation(65), events, windows).outcome is Outcome.PASSED
    assert _check_one(_observation(-5.001), events, windows).outcome is Outcome.FAILED
    assert _check_one(_observation(65.001), events, windows).outcome is Outcome.FAILED


def test_the_nearest_timed_event_is_matched_even_when_another_window_holds_the_moment() -> None:
    events = [_event("a", 3, 0), _event("b", 3, 100)]
    windows = {("a", 3): _window(-60, 60), ("b", 3): _window(40, 160)}

    checked = _check_one(_observation(45), events, windows)

    assert checked.event == events[0]
    assert checked.outcome is Outcome.PASSED


def test_events_equally_near_are_taken_in_trip_key_order() -> None:
    events = [_event("b", 3, 20), _event("a", 3, -20)]

    checked = _check_one(_observation(0), events)

    assert checked.event == events[1]


def test_an_event_more_than_5_minutes_away_does_not_match() -> None:
    events = [_event("a", 3, 300.001)]

    assert _check_one(_observation(0), events).outcome is Outcome.NO_MATCH
    assert _check_one(_observation(0.001), events).outcome is not Outcome.NO_MATCH


def test_events_at_other_platforms_do_not_match() -> None:
    events = [_event("a", 3, 10, stop_id=OTHER_PLATFORM)]

    assert _check_one(_observation(0), events).outcome is Outcome.NO_MATCH


def test_a_named_route_limits_the_match_to_that_route() -> None:
    events = [_event("a", 3, 5, route_id="Org"), _event("b", 3, 40, route_id="Brn")]

    assert _check_one(_observation(0, route_id="Brn"), events).event == events[1]
    assert _check_one(_observation(0), events).event == events[0]


def test_a_timed_event_with_no_window_is_reported_apart() -> None:
    checked = _check_one(_observation(0), [_event("a", 3, 10)])

    assert checked.outcome is Outcome.NO_WINDOW
    assert checked.difference == timedelta(seconds=-10)


def test_a_window_with_null_ends_counts_as_no_window() -> None:
    windows = {("a", 3): ArrivalWindow(None, None)}

    assert _check_one(_observation(0), [_event("a", 3, 10)], windows).outcome is Outcome.NO_WINDOW


def test_an_untimed_event_between_its_trips_timed_arrivals_takes_the_observation() -> None:
    events = [_event("a", 2, -600, OTHER_PLATFORM), _event("a", 3, None), _event("a", 4, 600, "x")]

    checked = _check_one(_observation(0), events)

    assert checked.outcome is Outcome.UNTIMED
    assert checked.event == events[1]
    assert checked.difference is None


def test_an_untimed_event_skips_untimed_neighbours_to_find_its_bounds() -> None:
    events = [
        _event("a", 1, -900, "w"),
        _event("a", 2, None, "x"),
        _event("a", 3, None),
        _event("a", 4, None, "y"),
        _event("a", 5, 900, "z"),
    ]

    assert _check_one(_observation(0), events).outcome is Outcome.UNTIMED


def test_an_untimed_event_outside_its_trips_timed_arrivals_does_not_match() -> None:
    events = [_event("a", 2, -600, OTHER_PLATFORM), _event("a", 3, None), _event("a", 4, -300, "x")]

    assert _check_one(_observation(0), events).outcome is Outcome.NO_MATCH


def test_an_untimed_event_with_no_timed_arrival_on_one_side_does_not_match() -> None:
    first_untimed = [_event("a", 1, None), _event("a", 2, 600, OTHER_PLATFORM)]
    last_untimed = [_event("b", 1, -600, OTHER_PLATFORM), _event("b", 2, None)]

    assert _check_one(_observation(0), first_untimed).outcome is Outcome.NO_MATCH
    assert _check_one(_observation(0), last_untimed).outcome is Outcome.NO_MATCH


def test_a_timed_event_within_the_limit_wins_over_a_bracketing_untimed_one() -> None:
    events = [
        _event("a", 2, -600, OTHER_PLATFORM),
        _event("a", 3, None),
        _event("a", 4, 600, "x"),
        _event("b", 3, 200),
    ]

    assert _check_one(_observation(0), events).event == events[3]


def test_the_summary_counts_each_outcome_and_sizes_differences_of_timed_matches() -> None:
    events = [_event("a", 3, 10), _event("b", 3, 1000), _event("c", 3, 2000), _event("d", 3, None)]
    windows = {("a", 3): _window(0, 20), ("b", 3): _window(980, 1020)}
    observations = [
        _observation(12, number=1),  # passes, 2 seconds after
        _observation(970, number=2),  # fails, 30 seconds before
        _observation(2004, number=3),  # no window, 4 seconds after
        _observation(5000, number=4),  # no match
    ]

    summary = summarize(check_observations(observations, events, windows))

    assert summary.counts == {
        Outcome.PASSED: 1,
        Outcome.FAILED: 1,
        Outcome.NO_MATCH: 1,
        Outcome.UNTIMED: 0,
        Outcome.NO_WINDOW: 1,
    }
    assert summary.median_difference == timedelta(seconds=4)
    # 4 seconds plus 0.8 of the step to 30, as the sizes are 2, 4 and 30.
    assert summary.p90_difference == timedelta(seconds=24.8)


def test_one_timed_match_is_its_own_median_and_90th_percentile() -> None:
    checked = check_observations([_observation(3)], [_event("a", 3, 0)], {})

    summary = summarize(checked)

    assert summary.median_difference == summary.p90_difference == timedelta(seconds=3)


def test_a_summary_with_no_timed_matches_has_no_differences() -> None:
    summary = summarize(check_observations([_observation(0)], [], {}))

    assert summary.counts[Outcome.NO_MATCH] == 1
    assert summary.median_difference is None
    assert summary.p90_difference is None


def _timed_matches(passing: int, failing: int, stations: int) -> list[CheckedObservation]:
    """Observations each matched to its own timed event, spread over the stations in turn."""
    events = []
    windows = {}
    observations = []
    for number in range(passing + failing):
        trip_key = f"t{number:03d}"
        station = f"4{number % stations:04d}"
        events.append(_event(trip_key, 3, number * 1000, parent_station=station))
        windows[(trip_key, 3)] = _window(number * 1000 - 20, number * 1000 + 20)
        offset = 0 if number < passing else 60
        observations.append(_observation(number * 1000 + offset, number=number))
    return check_observations(observations, events, windows)


def test_the_check_passes_at_30_timed_matches_90_percent_passing_at_2_stations() -> None:
    verdict = judge(_timed_matches(passing=27, failing=3, stations=2))

    assert (verdict.timed_matches, verdict.passed, verdict.stations) == (30, 27, 2)
    assert verdict.passes


def test_the_check_fails_with_fewer_than_30_timed_matches() -> None:
    assert not judge(_timed_matches(passing=29, failing=0, stations=2)).passes


def test_the_check_fails_below_90_percent_passing() -> None:
    assert not judge(_timed_matches(passing=35, failing=5, stations=2)).passes


def test_the_check_fails_at_one_station() -> None:
    assert not judge(_timed_matches(passing=30, failing=0, stations=1)).passes


def test_a_timed_match_with_no_window_counts_against_the_check() -> None:
    checked = _timed_matches(passing=30, failing=0, stations=2)
    without_window = check_observations(
        [_observation(99_000, number=99)], [_event("w", 3, 99_000, parent_station="40000")], {}
    )

    verdict = judge(checked + without_window)

    assert (verdict.timed_matches, verdict.passed) == (31, 30)


def test_untimed_and_unmatched_observations_do_not_count_toward_the_check() -> None:
    events = [_event("a", 2, -600, OTHER_PLATFORM), _event("a", 3, None), _event("a", 4, 600, "x")]
    checked = check_observations(
        [_observation(0, number=1), _observation(5000, number=2)], events, {}
    )

    assert judge(checked).timed_matches == 0
