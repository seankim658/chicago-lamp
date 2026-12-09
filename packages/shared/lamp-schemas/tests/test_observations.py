import json

import pytest
from lamp_schemas import (
    OBSERVATION_FORMAT,
    ColumnType,
    ObservationFormatError,
    parse_observation_format,
)


def _column(**changes: object) -> dict[str, object]:
    column: dict[str, object] = {
        "name": "stop_id",
        "type": "text",
        "required": True,
        "meaning": "The platform.",
    }
    column.update(changes)
    return column


def _format_text(**changes: object) -> str:
    loaded: dict[str, object] = {"description": "Arrivals.", "version": 1, "columns": [_column()]}
    loaded.update(changes)
    return json.dumps(loaded)


def test_observations_have_their_columns_in_order() -> None:
    assert [column.name for column in OBSERVATION_FORMAT.columns] == [
        "format_version",
        "observation_id",
        "stop_id",
        "route_id",
        "observed_utc_ms",
        "clock_offset_ms",
        "clock_checked_utc_ms",
    ]


def test_only_the_route_may_be_left_empty() -> None:
    assert OBSERVATION_FORMAT.optional == {"route_id"}


def test_times_and_the_version_are_whole_numbers() -> None:
    types = {column.name: column.type for column in OBSERVATION_FORMAT.columns}

    assert types["format_version"] is ColumnType.INTEGER
    assert types["observed_utc_ms"] is ColumnType.INTEGER
    assert types["clock_offset_ms"] is ColumnType.INTEGER
    assert types["clock_checked_utc_ms"] is ColumnType.INTEGER


def test_the_format_starts_at_version_1() -> None:
    assert OBSERVATION_FORMAT.version == 1


def test_a_format_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(ObservationFormatError, match="JSON object"):
        parse_observation_format("[]")


@pytest.mark.parametrize("version", [0, "1", True, None])
def test_a_version_that_is_not_a_whole_number_from_1_is_refused(version: object) -> None:
    with pytest.raises(ObservationFormatError, match="version"):
        parse_observation_format(_format_text(version=version))


def test_a_format_with_no_columns_is_refused() -> None:
    with pytest.raises(ObservationFormatError, match="non-empty list"):
        parse_observation_format(_format_text(columns=[]))


def test_a_column_with_a_missing_or_extra_key_is_refused() -> None:
    extra = _column(unit="ms")
    missing = _column()
    del missing["meaning"]

    for column in (extra, missing):
        with pytest.raises(ObservationFormatError, match="exactly"):
            parse_observation_format(_format_text(columns=[column]))


def test_a_column_type_other_than_text_or_integer_is_refused() -> None:
    with pytest.raises(ObservationFormatError, match="'timestamp'"):
        parse_observation_format(_format_text(columns=[_column(type="timestamp")]))


def test_a_required_flag_that_is_not_true_or_false_is_refused() -> None:
    with pytest.raises(ObservationFormatError, match="'yes'"):
        parse_observation_format(_format_text(columns=[_column(required="yes")]))


def test_a_column_with_no_meaning_is_refused() -> None:
    with pytest.raises(ObservationFormatError, match="meaning"):
        parse_observation_format(_format_text(columns=[_column(meaning="")]))


def test_two_columns_with_one_name_are_refused() -> None:
    with pytest.raises(ObservationFormatError, match="unique"):
        parse_observation_format(_format_text(columns=[_column(), _column()]))
