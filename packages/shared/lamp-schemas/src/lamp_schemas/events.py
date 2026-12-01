"""The values event files share across modes."""

from enum import StrEnum


class TimeMethod(StrEnum):
    """How an event's time was found from the pings."""

    # A ping placed the vehicle at the stop at that time.
    OBSERVED = "observed"
    # The time was worked out between two pings on either side of the stop.
    INTERPOLATED = "interpolated"
    # The time is the midpoint between the last poll before a change and the first after it.
    POLL_CHANGE = "poll_change"
