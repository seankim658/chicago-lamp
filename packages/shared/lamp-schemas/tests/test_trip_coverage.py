from datetime import date

from lamp_schemas import TRIP_COVERAGE_COLUMNS, Mode, trip_coverage_key


def test_a_trip_coverage_file_sits_under_its_mode_and_service_date() -> None:
    key = trip_coverage_key(Mode.BUS, date(2026, 11, 27))

    assert key == "trip_coverage/bus/2026-11-27.parquet"


def test_trip_coverage_files_have_their_columns_in_order() -> None:
    assert [column.name for column in TRIP_COVERAGE_COLUMNS] == [
        "service_date",
        "route_id",
        "direction_id",
        "block_start_hour",
        "scheduled_trips",
        "seen_trips",
        "cancelled_trips",
        "unscheduled_trips",
        "static_version",
        "pipeline_version",
    ]
