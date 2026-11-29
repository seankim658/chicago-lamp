"""The feeds the archive holds, by the name each one is stored under."""

from enum import StrEnum


class Feed(StrEnum):
    """A feed in the archive.

    Each value names the feed's folder in storage, so it never changes.
    """

    BUS_VEHICLES = "bus_vehicles"
    BUS_ROUTES = "bus_routes"
    BUS_PATTERNS = "bus_patterns"
    TRAIN_POSITIONS = "train_positions"
    GTFSRT_VEHICLE_POSITIONS = "gtfsrt_vehicle_positions"
    GTFSRT_TRIP_UPDATES = "gtfsrt_trip_updates"
    GTFSRT_SERVICE_ALERTS = "gtfsrt_service_alerts"

    @property
    def extension(self) -> str:
        """The file extension of the feed's raw responses, which is the format asked for."""
        if self in _PROTOBUF_FEEDS:
            return "pb"
        return "json"


_PROTOBUF_FEEDS = frozenset(
    {Feed.GTFSRT_VEHICLE_POSITIONS, Feed.GTFSRT_TRIP_UPDATES, Feed.GTFSRT_SERVICE_ALERTS}
)
