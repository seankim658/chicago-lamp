from datetime import date

from lamp_schemas import ARRIVAL_WINDOW_COLUMNS, rail_arrival_window_key


def test_a_rail_arrival_window_file_sits_under_its_service_date() -> None:
    key = rail_arrival_window_key(date(2026, 11, 27))

    assert key == "arrival_windows/rail/2026-11-27.parquet"


def test_arrival_window_files_have_their_columns_in_order() -> None:
    assert [column.name for column in ARRIVAL_WINDOW_COLUMNS] == [
        "service_date",
        "trip_key",
        "stop_sequence",
        "last_before",
        "first_after",
        "pipeline_version",
    ]
