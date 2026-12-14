import base64

import pytest
from google.transit import gtfs_realtime_pb2
from lamp_compact.errors import InvalidRowError
from lamp_compact.protobuf_rows import UNKNOWN_FIELDS_KEY, field_paths
from lamp_compact.rows import read_rows
from lamp_schemas import GTFSRT_TRIP_UPDATE_TABLE, GTFSRT_VEHICLE_POSITION_TABLE, Feed

FEED = Feed.GTFSRT_VEHICLE_POSITIONS
HEADER_TIMESTAMP = 1_765_454_400
# Field 999 of a vehicle position, as a varint holding 1. No version of the
# specification defines it.
UNKNOWN_FIELD = bytes([0xB8, 0x3E, 0x01])


def message() -> gtfs_realtime_pb2.FeedMessage:
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = HEADER_TIMESTAMP
    return feed


def bus(feed: gtfs_realtime_pb2.FeedMessage) -> gtfs_realtime_pb2.VehiclePosition:
    """A hand-written bus in the shape CTA sends one, holding no CTA data."""
    entity = feed.entity.add(id="7")
    vehicle = entity.vehicle
    vehicle.trip.trip_id = "100200"
    vehicle.trip.route_id = "X1"
    vehicle.trip.start_time = "24:02:00"
    vehicle.trip.start_date = "20261211"
    vehicle.trip.schedule_relationship = gtfs_realtime_pb2.TripDescriptor.SCHEDULED
    vehicle.vehicle.id = "1001"
    vehicle.position.latitude = 41.5
    vehicle.position.longitude = -87.25
    vehicle.timestamp = HEADER_TIMESTAMP - 40
    return vehicle


def rows(feed: gtfs_realtime_pb2.FeedMessage) -> list[dict[str, object]]:
    return read_rows(FEED, feed.SerializeToString())


def test_the_table_has_a_column_for_every_single_valued_vehicle_position_field() -> None:
    columns = [column.name for column in GTFSRT_VEHICLE_POSITION_TABLE.fields]

    assert columns == ["id", *field_paths(gtfs_realtime_pb2.VehiclePosition)]


def test_a_vehicle_position_keeps_each_field_under_its_path_as_sent() -> None:
    feed = message()
    bus(feed)

    (row,) = rows(feed)

    assert {name: value for name, value in row.items() if value is not None} == {
        "header_timestamp": HEADER_TIMESTAMP,
        "id": "7",
        "trip_trip_id": "100200",
        "trip_route_id": "X1",
        "trip_start_time": "24:02:00",
        "trip_start_date": "20261211",
        "trip_schedule_relationship": "SCHEDULED",
        "vehicle_id": "1001",
        "position_latitude": 41.5,
        "position_longitude": -87.25,
        "timestamp": HEADER_TIMESTAMP - 40,
    }


def test_every_column_is_in_the_row_and_a_field_not_set_is_null() -> None:
    feed = message()
    bus(feed)

    (row,) = rows(feed)

    names = [column.name for column in GTFSRT_VEHICLE_POSITION_TABLE.columns]
    assert set(row) == set(names) - {"poll_time_utc", "raw_path", "timestamp_utc"}
    assert row["trip_direction_id"] is None
    assert row["current_status"] is None
    assert row["extra_fields"] is None


def test_an_enum_keeps_its_name_and_a_number_set_to_0_is_kept() -> None:
    feed = message()
    vehicle = bus(feed)
    vehicle.trip.direction_id = 0
    vehicle.current_status = gtfs_realtime_pb2.VehiclePosition.STOPPED_AT

    (row,) = rows(feed)

    assert row["trip_direction_id"] == 0
    assert row["current_status"] == "STOPPED_AT"


def test_repeated_fields_and_other_entity_fields_go_to_extra_fields() -> None:
    feed = message()
    vehicle = bus(feed)
    carriage = vehicle.multi_carriage_details.add(id="car-1", carriage_sequence=1)
    carriage.occupancy_status = gtfs_realtime_pb2.VehiclePosition.FULL
    feed.entity[0].is_deleted = False

    (row,) = rows(feed)

    assert row["extra_fields"] == {
        "is_deleted": False,
        "vehicle": {
            "multi_carriage_details": [
                {"id": "car-1", "carriage_sequence": 1, "occupancy_status": "FULL"}
            ]
        },
    }


def test_an_entity_without_a_vehicle_has_no_row() -> None:
    feed = message()
    bus(feed)
    alert = feed.entity.add(id="alert")
    alert.alert.header_text.translation.add(text="Example")

    assert [row["id"] for row in rows(feed)] == ["7"]


def test_an_entity_holding_unknown_fields_keeps_its_whole_encoding() -> None:
    feed = message()
    bus(feed).MergeFromString(UNKNOWN_FIELD)

    (row,) = rows(feed)

    extra = row["extra_fields"]
    assert isinstance(extra, dict)
    kept = gtfs_realtime_pb2.FeedEntity.FromString(base64.b64decode(extra[UNKNOWN_FIELDS_KEY]))
    assert kept == feed.entity[0]


def test_a_response_with_no_vehicles_has_no_rows() -> None:
    assert rows(message()) == []


@pytest.mark.parametrize(
    ("body", "error"),
    [
        (b"\xff\xff\xff", "body is not a GTFS-Realtime message"),
        (b"", "GTFS-Realtime message has no header"),
    ],
    ids=["not protobuf", "no header"],
)
def test_a_body_that_is_not_a_feed_message_stops_the_response(body: bytes, error: str) -> None:
    with pytest.raises(InvalidRowError, match=error):
        read_rows(FEED, body)


def trip_update(feed: gtfs_realtime_pb2.FeedMessage) -> gtfs_realtime_pb2.TripUpdate:
    """A hand-written trip update in the shape CTA sends one, holding no CTA data."""
    update = feed.entity.add(id="9").trip_update
    update.trip.trip_id = "100200"
    update.trip.route_id = "X1"
    update.trip.start_date = "20261211"
    update.trip.schedule_relationship = gtfs_realtime_pb2.TripDescriptor.SCHEDULED
    update.vehicle.id = "1001"
    update.timestamp = HEADER_TIMESTAMP - 20
    stop = update.stop_time_update.add(stop_sequence=4, stop_id="S4")
    stop.arrival.time = HEADER_TIMESTAMP + 60
    return update


def trip_update_rows(feed: gtfs_realtime_pb2.FeedMessage) -> list[dict[str, object]]:
    return read_rows(Feed.GTFSRT_TRIP_UPDATES, feed.SerializeToString())


def test_the_trip_update_table_has_a_column_for_each_documented_field() -> None:
    columns = [column.name for column in GTFSRT_TRIP_UPDATE_TABLE.fields]
    documented = ("trip", "vehicle", "timestamp", "delay")

    assert columns == ["id", *field_paths(gtfs_realtime_pb2.TripUpdate, documented)]


def test_a_trip_update_keeps_its_trip_and_vehicle_and_its_stop_times_as_json() -> None:
    feed = message()
    trip_update(feed)

    (row,) = trip_update_rows(feed)

    assert {name: value for name, value in row.items() if value is not None} == {
        "header_timestamp": HEADER_TIMESTAMP,
        "id": "9",
        "trip_trip_id": "100200",
        "trip_route_id": "X1",
        "trip_start_date": "20261211",
        "trip_schedule_relationship": "SCHEDULED",
        "vehicle_id": "1001",
        "timestamp": HEADER_TIMESTAMP - 20,
        "extra_fields": {
            "trip_update": {
                "stop_time_update": [
                    {
                        "stop_sequence": 4,
                        "stop_id": "S4",
                        # The JSON mapping writes a 64-bit number as text.
                        "arrival": {"time": str(HEADER_TIMESTAMP + 60)},
                    }
                ]
            }
        },
    }


def test_a_cancelled_trip_keeps_its_relationship() -> None:
    feed = message()
    update = trip_update(feed)
    update.trip.schedule_relationship = gtfs_realtime_pb2.TripDescriptor.CANCELED
    update.ClearField("stop_time_update")

    (row,) = trip_update_rows(feed)

    assert row["trip_schedule_relationship"] == "CANCELED"
    assert row["extra_fields"] is None


def test_every_entity_of_a_trip_updates_response_is_a_row() -> None:
    feed = message()
    trip_update(feed)
    shape = feed.entity.add(id="shape-1").shape
    shape.shape_id = "detour-1"
    shape.encoded_polyline = "_p~iF~ps|U"

    rows = trip_update_rows(feed)

    assert [row["id"] for row in rows] == ["9", "shape-1"]
    assert rows[1]["trip_trip_id"] is None
    assert rows[1]["timestamp"] is None
    assert rows[1]["extra_fields"] == {
        "shape": {"shape_id": "detour-1", "encoded_polyline": "_p~iF~ps|U"}
    }
