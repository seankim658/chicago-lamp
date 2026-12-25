"""The event files inference writes, one per mode and service date, and the values they share.

Bus and rail files have the same columns, with a mode's own columns null in
the other mode's files. Times are UTC instants, to be read in Chicago time.
The scheduled arrival and start are instead seconds after the start of the
service date, as MBTA LAMP writes them. That start is noon minus 12 hours in
Chicago, so a value can pass 86,400, or be negative for a late train filed
under the date after its schedule's.
"""

from datetime import date
from enum import StrEnum

from .columns import Column, ColumnType

EVENTS_PREFIX = "events/"


class Mode(StrEnum):
    BUS = "bus"
    RAIL = "rail"


class TimeMethod(StrEnum):
    """How an event's time was found from the pings."""

    # A ping placed the vehicle at the stop at that time.
    OBSERVED = "observed"
    # The time was worked out between two pings on either side of the stop.
    INTERPOLATED = "interpolated"
    # The time is halfway between the prdt of a train's last ping before its next station
    # changed and of its first ping after.
    POLL_CHANGE = "poll_change"


_TEXT = ColumnType.TEXT
_INTEGER = ColumnType.INTEGER
_TIMESTAMP = ColumnType.TIMESTAMP

# One row per trip per stop or station it passed, in this order.
EVENT_COLUMNS = (
    Column("service_date", ColumnType.DATE),
    Column("mode", _TEXT),
    # The GTFS route.
    Column("route_id", _TEXT),
    # The GTFS direction, 0 or 1.
    Column("direction_id", _INTEGER),
    # The schedule's name for that direction, such as North.
    Column("direction", _TEXT),
    # Where the matched GTFS trip ends, as its signs put it.
    Column("direction_destination", _TEXT),
    # The project's own trip identifier, the same on every rerun.
    Column("trip_key", _TEXT),
    # The matched GTFS trip, or null.
    Column("trip_id", _TEXT),
    # When the matched GTFS trip is scheduled to start, in seconds after the service date's start.
    Column("start_time", _INTEGER),
    # How many stops the observed trip has in the file.
    Column("stop_count", _INTEGER),
    # The bus number or the train's run number.
    Column("vehicle_label", _TEXT),
    # The bus pattern, null for rail.
    Column("pattern_id", _TEXT),
    Column("stop_id", _TEXT),
    # The GTFS parent station, rail only.
    Column("parent_station", _TEXT),
    # The order of the stop within the observed trip, from 1.
    Column("stop_sequence", _INTEGER),
    Column("arrival_dt", _TIMESTAMP),
    Column("arrival_method", _TEXT),
    Column("departure_dt", _TIMESTAMP),
    Column("departure_method", _TEXT),
    # From the previous stop's departure to this stop's arrival.
    Column("travel_time_seconds", _INTEGER),
    Column("dwell_time_seconds", _INTEGER),
    # When the matched GTFS trip is scheduled to arrive, in seconds after the service date's start.
    Column("scheduled_arrival_time", _INTEGER),
    # Seconds between the same two stops in the matched GTFS trip.
    Column("scheduled_travel_time", _INTEGER),
    # Seconds from the scheduled arrival in the matched GTFS trip, positive when late.
    Column("arrival_delay_seconds", _INTEGER),
    # Departure to departure at this stop, on the same route and direction.
    Column("headway_seconds", _INTEGER),
    # Seconds the schedule leaves between the trip due here before and the matched GTFS trip.
    Column("scheduled_headway_seconds", _INTEGER),
    # The bus's passenger load, null for rail.
    Column("passenger_load", _TEXT),
    Column("detoured", ColumnType.BOOLEAN),
    # The SHA-256 of the GTFS zip used.
    Column("static_version", _TEXT),
    # The version of the code that wrote the row.
    Column("pipeline_version", _TEXT),
)


def event_key(mode: Mode, service_date: date) -> str:
    """The private event file of one mode and service date."""
    return f"{EVENTS_PREFIX}{mode.value}/{service_date.isoformat()}.parquet"
