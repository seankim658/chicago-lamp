from contextlib import closing
from pathlib import Path

import duckdb
import pytest
from lamp_duck import connect, parquet_rows, write_parquet


def _setting(connection: duckdb.DuckDBPyConnection, name: str) -> object:
    result = connection.execute("SELECT current_setting(?)", [name]).fetchone()
    assert result is not None
    return result[0]


def test_the_connection_uses_the_memory_limit_it_is_given(tmp_path: Path) -> None:
    with closing(connect(tmp_path, 256)) as connection:
        # DuckDB reads MB as 1000 * 1000 bytes and shows the limit in MiB.
        assert _setting(connection, "memory_limit") == "244.1 MiB"


def test_the_connection_runs_one_thread_in_utc_and_spills_to_the_folder(tmp_path: Path) -> None:
    with closing(connect(tmp_path, 256)) as connection:
        assert _setting(connection, "threads") == 1
        assert _setting(connection, "TimeZone") == "UTC"
        assert _setting(connection, "temp_directory") == str(tmp_path)


def test_a_written_file_holds_every_row_of_the_query_compressed_with_zstd(tmp_path: Path) -> None:
    path = tmp_path / "numbers.parquet"
    with closing(connect(tmp_path, 256)) as connection:
        write_parquet(connection, "SELECT range AS n FROM range(5)", path)

        assert parquet_rows(connection, path) == 5
        codecs = connection.execute(
            "SELECT DISTINCT compression FROM parquet_metadata(?)", [str(path)]
        ).fetchall()
    assert codecs == [("ZSTD",)]


def test_a_path_holding_a_quote_still_writes_and_counts(tmp_path: Path) -> None:
    path = tmp_path / "it's.parquet"
    with closing(connect(tmp_path, 256)) as connection:
        write_parquet(connection, "SELECT 1 AS n", path)

        assert parquet_rows(connection, path) == 1


def test_a_row_group_size_splits_the_file_into_groups_of_that_many_rows(tmp_path: Path) -> None:
    path = tmp_path / "numbers.parquet"
    with closing(connect(tmp_path, 256)) as connection:
        write_parquet(connection, "SELECT range AS n FROM range(10000)", path, row_group_rows=4096)

        groups = connection.execute(
            "SELECT DISTINCT row_group_id, row_group_num_rows FROM parquet_metadata(?) ORDER BY 1",
            [str(path)],
        ).fetchall()
    assert groups == [(0, 4096), (1, 4096), (2, 1808)]


def test_a_row_group_of_no_rows_is_refused(tmp_path: Path) -> None:
    with (
        closing(connect(tmp_path, 256)) as connection,
        pytest.raises(ValueError, match="at least 1 row"),
    ):
        write_parquet(connection, "SELECT 1 AS n", tmp_path / "n.parquet", row_group_rows=0)
