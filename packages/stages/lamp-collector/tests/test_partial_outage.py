from datetime import UTC, datetime, timedelta

from lamp_collector.journal_attempts import Attempt
from lamp_collector.partial_outage import lost_call_problems
from lamp_schemas import Feed

NOW = datetime(2026, 12, 2, 23, 16, 20, tzinfo=UTC)
BUS = Feed.BUS_VEHICLES
TRAIN = Feed.TRAIN_POSITIONS
FEEDS = frozenset({BUS, TRAIN})
# The window runs from 23:00:20 until 23:15:20, holding the 30 polls from 23:00:30.
FIRST_POLL = datetime(2026, 12, 2, 23, 0, 30, tzinfo=UTC)
LAST_POLL = datetime(2026, 12, 2, 23, 15, 0, tzinfo=UTC)
POLLS = [FIRST_POLL + timedelta(seconds=30 * n) for n in range(30)]


def polls(feed: Feed, lost: int, times: list[datetime] = POLLS) -> list[Attempt]:
    """One call per poll, the first `lost` of them failing on both attempts."""
    attempts: list[Attempt] = []
    for number, poll in enumerate(times):
        ok = number >= lost
        attempts.append(Attempt(feed.value, poll, 0, ok))
        if not ok:
            attempts.append(Attempt(feed.value, poll, 0, False))
    return attempts


def test_feeds_that_lost_no_calls_are_healthy() -> None:
    attempts = polls(BUS, lost=0) + polls(TRAIN, lost=0)

    assert lost_call_problems(attempts, NOW, FEEDS) == []


def test_exactly_10_percent_lost_is_not_reported() -> None:
    attempts = polls(BUS, lost=0) + polls(TRAIN, lost=3)

    assert lost_call_problems(attempts, NOW, FEEDS) == []


def test_over_10_percent_lost_is_reported_with_its_counts() -> None:
    attempts = polls(BUS, lost=0) + polls(TRAIN, lost=4)

    assert lost_call_problems(attempts, NOW, FEEDS) == [
        "train_positions: 4 of 30 calls (13.3%) failed on every attempt "
        "in the 15 minutes to 23:15:20 UTC"
    ]


def test_a_call_rescued_by_its_retry_is_not_lost() -> None:
    attempts = polls(TRAIN, lost=0)
    for poll in POLLS[:10]:
        attempts.append(Attempt(TRAIN.value, poll, 0, False))

    assert lost_call_problems(attempts, NOW, {TRAIN}) == []


def test_lost_calls_are_counted_one_by_one_not_by_poll() -> None:
    attempts: list[Attempt] = []
    for poll in POLLS:
        for call_index in range(10):
            attempts.append(Attempt(BUS.value, poll, call_index, ok=call_index != 0))

    assert lost_call_problems(attempts, NOW, {BUS}) == []

    attempts.append(Attempt(BUS.value, FIRST_POLL, 1, ok=False))
    attempts.remove(Attempt(BUS.value, FIRST_POLL, 1, ok=True))

    assert lost_call_problems(attempts, NOW, {BUS}) == [
        "bus_vehicles: 31 of 300 calls (10.3%) failed on every attempt "
        "in the 15 minutes to 23:15:20 UTC"
    ]


def test_polls_in_the_newest_minute_are_left_out() -> None:
    settling = [LAST_POLL + timedelta(seconds=30 * n) for n in range(1, 3)]
    attempts = polls(TRAIN, lost=0) + polls(TRAIN, lost=2, times=settling)

    assert lost_call_problems(attempts, NOW, {TRAIN}) == []


def test_polls_before_the_window_are_left_out() -> None:
    earlier = [FIRST_POLL - timedelta(seconds=30 * n) for n in range(1, 11)]
    attempts = polls(TRAIN, lost=0) + polls(TRAIN, lost=10, times=earlier)

    assert lost_call_problems(attempts, NOW, {TRAIN}) == []


def test_a_feed_with_no_calls_in_the_window_is_not_reported() -> None:
    assert lost_call_problems(polls(BUS, lost=0), NOW, FEEDS) == []


def test_feeds_outside_the_expected_set_are_not_checked() -> None:
    attempts = polls(BUS, lost=0) + polls(TRAIN, lost=30)

    assert lost_call_problems(attempts, NOW, {BUS}) == []
