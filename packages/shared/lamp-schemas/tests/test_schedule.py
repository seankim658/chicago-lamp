from lamp_schemas import GTFS_TABLES_PREFIX, gtfs_table_key


def test_a_table_sits_in_its_version_folder() -> None:
    key = gtfs_table_key("a" * 64, "stop_times")

    assert key == f"{GTFS_TABLES_PREFIX}{'a' * 64}/stop_times.parquet"
