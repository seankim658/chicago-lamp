from collections.abc import Callable, Sequence

import pytest
from lamp_publish.stats import FileStats, UnreadableFileError, file_stats

ParquetMaker = Callable[[Sequence[str | None]], bytes]


def test_a_file_gives_its_row_count_and_pipeline_version(parquet_file: ParquetMaker) -> None:
    assert file_stats(parquet_file(["0.0.0", "0.0.0", "0.0.0"])) == FileStats(3, "0.0.0")


def test_a_file_with_no_rows_has_no_pipeline_version(parquet_file: ParquetMaker) -> None:
    assert file_stats(parquet_file([])) == FileStats(0, None)


def test_a_file_whose_rows_name_two_pipeline_versions_is_unreadable(
    parquet_file: ParquetMaker,
) -> None:
    with pytest.raises(UnreadableFileError, match="2 pipeline versions"):
        file_stats(parquet_file(["0.0.0", "0.0.1"]))


def test_data_that_is_not_parquet_is_unreadable() -> None:
    with pytest.raises(UnreadableFileError, match="it can't be read as Parquet"):
        file_stats(b"not parquet")
