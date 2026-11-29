from collections.abc import Callable

import pytest
from lamp_gtfs.feed import REQUIRED_FILES, InvalidFeedError, check_feed

MakeFeed = Callable[..., bytes]


def test_a_zip_with_the_core_files_passes(make_feed: MakeFeed) -> None:
    check_feed(make_feed())


def test_calendar_dates_alone_is_enough(make_feed: MakeFeed) -> None:
    names = (*REQUIRED_FILES, "calendar_dates.txt")

    check_feed(make_feed(names))


def test_a_file_that_is_not_a_zip_is_refused() -> None:
    with pytest.raises(InvalidFeedError, match="not a zip"):
        check_feed(b"<html>Service unavailable</html>")


def test_a_missing_core_file_is_named(make_feed: MakeFeed) -> None:
    names = (*(name for name in REQUIRED_FILES if name != "stop_times.txt"), "calendar.txt")

    with pytest.raises(InvalidFeedError, match=r"lacks stop_times\.txt$"):
        check_feed(make_feed(names))


def test_a_feed_with_no_calendar_is_refused(make_feed: MakeFeed) -> None:
    with pytest.raises(InvalidFeedError, match=r"neither calendar\.txt nor calendar_dates\.txt"):
        check_feed(make_feed(REQUIRED_FILES))


def test_core_files_inside_a_folder_do_not_count(make_feed: MakeFeed) -> None:
    names = tuple(f"google_transit/{name}" for name in (*REQUIRED_FILES, "calendar.txt"))

    with pytest.raises(InvalidFeedError, match=r"lacks agency\.txt"):
        check_feed(make_feed(names))
