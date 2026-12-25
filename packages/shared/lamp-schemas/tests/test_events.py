from datetime import date

from lamp_schemas import EVENT_COLUMNS, ColumnType, Mode, TimeMethod, event_key


def test_time_methods_are_named_as_event_files_write_them() -> None:
    assert [method.value for method in TimeMethod] == ["observed", "interpolated", "poll_change"]


def test_event_files_have_the_published_columns_in_order() -> None:
    assert [column.name for column in EVENT_COLUMNS] == [
        "service_date",
        "mode",
        "route_id",
        "direction_id",
        "direction",
        "direction_destination",
        "trip_key",
        "trip_id",
        "start_time",
        "stop_count",
        "vehicle_label",
        "pattern_id",
        "stop_id",
        "parent_station",
        "stop_sequence",
        "arrival_dt",
        "arrival_method",
        "departure_dt",
        "departure_method",
        "travel_time_seconds",
        "dwell_time_seconds",
        "scheduled_arrival_time",
        "scheduled_travel_time",
        "arrival_delay_seconds",
        "headway_seconds",
        "scheduled_headway_seconds",
        "passenger_load",
        "detoured",
        "static_version",
        "pipeline_version",
    ]


def test_event_times_are_instants_and_counts_are_whole_seconds() -> None:
    types = {column.name: column.type for column in EVENT_COLUMNS}

    assert types["service_date"] is ColumnType.DATE
    assert {types["arrival_dt"], types["departure_dt"]} == {ColumnType.TIMESTAMP}
    seconds = [
        "start_time",
        "scheduled_arrival_time",
        "travel_time_seconds",
        "dwell_time_seconds",
        "scheduled_travel_time",
        "arrival_delay_seconds",
        "scheduled_headway_seconds",
    ]
    assert {
        types[name] for name in [*seconds, "headway_seconds", "stop_sequence", "stop_count"]
    } == {ColumnType.INTEGER}
    assert types["detoured"] is ColumnType.BOOLEAN


def test_each_mode_and_service_date_has_its_own_private_event_file() -> None:
    assert event_key(Mode.BUS, date(2026, 11, 27)) == "events/bus/2026-11-27.parquet"
    assert event_key(Mode.RAIL, date(2026, 11, 27)) == "events/rail/2026-11-27.parquet"
