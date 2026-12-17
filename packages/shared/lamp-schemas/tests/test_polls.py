from dataclasses import dataclass
from datetime import timedelta

from lamp_schemas import POLL_INTERVALS, Feed, poll_answered, poll_succeeded


@dataclass(frozen=True)
class Ok:
    vehicles: int | None = None


def test_every_feed_has_a_poll_interval() -> None:
    assert set(POLL_INTERVALS) == set(Feed)


def test_trip_updates_are_polled_every_15_minutes() -> None:
    assert POLL_INTERVALS[Feed.GTFSRT_TRIP_UPDATES] == timedelta(minutes=15)


def test_a_poll_with_every_call_ok_is_answered() -> None:
    assert poll_answered({0: Ok(), 1: Ok()})


def test_a_poll_with_a_call_not_yet_ok_is_not_answered() -> None:
    assert not poll_answered({0: Ok(), 1: None})


def test_a_poll_that_made_no_calls_is_not_answered() -> None:
    assert not poll_answered({})


def test_a_vehicle_poll_succeeds_when_its_calls_list_a_vehicle_between_them() -> None:
    assert poll_succeeded(Feed.BUS_VEHICLES, {0: Ok(0), 1: Ok(3)})


def test_a_vehicle_poll_that_lists_no_vehicles_fails_though_every_call_was_ok() -> None:
    assert not poll_succeeded(Feed.TRAIN_POSITIONS, {0: Ok(0)})


def test_a_poll_of_a_feed_without_vehicles_succeeds_when_every_call_was_ok() -> None:
    assert poll_succeeded(Feed.GTFSRT_TRIP_UPDATES, {0: Ok()})


def test_a_poll_with_a_failed_call_fails_whatever_its_vehicles() -> None:
    assert not poll_succeeded(Feed.BUS_VEHICLES, {0: Ok(40), 1: None})


def test_a_feed_named_by_its_stored_name_is_judged_as_the_feed() -> None:
    assert not poll_succeeded("gtfsrt_vehicle_positions", {0: Ok(0)})
