from lamp_schemas import Feed


def test_gtfs_realtime_feeds_are_protobuf_and_the_rest_json() -> None:
    extensions = {feed: feed.extension for feed in Feed}

    assert extensions == {
        Feed.BUS_VEHICLES: "json",
        Feed.BUS_ROUTES: "json",
        Feed.BUS_PATTERNS: "json",
        Feed.TRAIN_POSITIONS: "json",
        Feed.GTFSRT_VEHICLE_POSITIONS: "pb",
        Feed.GTFSRT_TRIP_UPDATES: "pb",
        Feed.GTFSRT_SERVICE_ALERTS: "pb",
    }
