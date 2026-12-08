from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from lamp_infer import observations
from lamp_infer.observations import InvalidObservationsError, Observation, read_observations
from lamp_schemas import OBSERVATION_FORMAT, ObservationFormatError

HEADER = (
    "format_version,observation_id,stop_id,route_id,observed_utc_ms,clock_offset_ms,"
    "clock_checked_utc_ms"
)
FIRST_ID = "0b6f3c1e-2d4a-4f5b-9c8d-7e6f5a4b3c2d"
SECOND_ID = "5a4b3c2d-1e0f-4a9b-8c7d-6e5f4a3b2c1d"
# 2026-12-08 at 15:04:05.123 UTC.
OBSERVED_MS = 1796742245123
# 42 seconds before it.
CHECKED_MS = OBSERVED_MS - 42000


def _write(tmp_path: Path, *rows: str, header: str = HEADER) -> Path:
    path = tmp_path / "observations.csv"
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


def _row(
    observation_id: str = FIRST_ID,
    route_id: str = "Brn",
    observed_ms: str = str(OBSERVED_MS),
    version: str = "1",
    checked_ms: str = str(CHECKED_MS),
) -> str:
    return f"{version},{observation_id},30074,{route_id},{observed_ms},-1250,{checked_ms}"


def test_a_row_becomes_an_observation_at_its_utc_instant(tmp_path: Path) -> None:
    read = read_observations(_write(tmp_path, _row()))

    assert read.observations == (
        Observation(
            observation_id=FIRST_ID,
            stop_id="30074",
            route_id="Brn",
            observed_at=datetime(2026, 12, 8, 15, 4, 5, 123000, tzinfo=UTC),
            clock_offset_ms=-1250,
            clock_checked_at=datetime(2026, 12, 8, 15, 3, 23, 123000, tzinfo=UTC),
        ),
    )
    assert read.repeated == 0


def test_an_empty_route_is_none(tmp_path: Path) -> None:
    read = read_observations(_write(tmp_path, _row(route_id="")))

    assert read.observations[0].route_id is None


def test_a_file_with_only_a_header_has_no_observations(tmp_path: Path) -> None:
    read = read_observations(_write(tmp_path))

    assert read.observations == ()


def test_blank_lines_are_skipped(tmp_path: Path) -> None:
    read = read_observations(_write(tmp_path, _row(), "", _row(observation_id=SECOND_ID)))

    assert [o.observation_id for o in read.observations] == [FIRST_ID, SECOND_ID]


def test_a_file_saved_with_a_byte_order_mark_is_read(tmp_path: Path) -> None:
    path = tmp_path / "observations.csv"
    path.write_text(f"{HEADER}\n{_row()}\n", encoding="utf-8-sig")

    assert len(read_observations(path).observations) == 1


def test_a_row_repeated_with_the_same_values_is_kept_once_and_counted(tmp_path: Path) -> None:
    read = read_observations(_write(tmp_path, _row(), _row(observation_id=SECOND_ID), _row()))

    assert [o.observation_id for o in read.observations] == [FIRST_ID, SECOND_ID]
    assert read.repeated == 1


def test_one_id_with_different_values_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, _row(), _row(route_id="P"))

    with pytest.raises(InvalidObservationsError, match=f"{FIRST_ID} appears twice"):
        read_observations(path)


@pytest.mark.parametrize(
    "header",
    [
        HEADER.replace("format_version,observation_id", "observation_id,format_version"),
        HEADER.replace("route_id,", ""),
        "",
    ],
)
def test_a_header_other_than_the_formats_columns_in_order_is_refused(
    tmp_path: Path, header: str
) -> None:
    with pytest.raises(InvalidObservationsError, match="the header must be"):
        read_observations(_write(tmp_path, _row(), header=header))


def test_a_row_with_the_wrong_number_of_values_is_refused(tmp_path: Path) -> None:
    with pytest.raises(InvalidObservationsError, match="line 2 has 5 values, but the format has 7"):
        read_observations(_write(tmp_path, "1,a,b,c,d"))


def test_another_format_version_is_refused(tmp_path: Path) -> None:
    with pytest.raises(InvalidObservationsError, match="line 2: format_version must be 1, not 2"):
        read_observations(_write(tmp_path, _row(version="2")))


@pytest.mark.parametrize("observed_ms", ["12.5", "1e9", " 12", "1_000", "noon"])
def test_a_time_that_is_not_a_whole_number_is_refused(tmp_path: Path, observed_ms: str) -> None:
    with pytest.raises(InvalidObservationsError, match="observed_utc_ms must be a whole number"):
        read_observations(_write(tmp_path, _row(observed_ms=observed_ms)))


def test_an_empty_required_value_is_refused(tmp_path: Path) -> None:
    with pytest.raises(InvalidObservationsError, match="line 2: observed_utc_ms is required"):
        read_observations(_write(tmp_path, _row(observed_ms="")))


@pytest.mark.parametrize(
    "observation_id",
    ["not-a-uuid", FIRST_ID.upper(), FIRST_ID.replace("-", ""), f"{{{FIRST_ID}}}"],
)
def test_an_id_that_is_not_a_lower_case_hyphenated_uuid_is_refused(
    tmp_path: Path, observation_id: str
) -> None:
    with pytest.raises(InvalidObservationsError, match="observation_id must be"):
        read_observations(_write(tmp_path, _row(observation_id=observation_id)))


def test_reading_refuses_to_start_when_the_shared_format_has_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changed = replace(OBSERVATION_FORMAT, version=2)
    monkeypatch.setattr(observations, "OBSERVATION_FORMAT", changed)

    with pytest.raises(ObservationFormatError, match="understands version 1"):
        read_observations(_write(tmp_path, _row()))


def test_a_file_as_the_website_writes_it_is_read(tmp_path: Path) -> None:
    path = tmp_path / "observations.csv"
    # The website's writer ends each line with CR LF and leaves an unknown route empty.
    path.write_bytes(
        f"{HEADER}\r\n"
        f"1,{FIRST_ID},30074,Brn,{OBSERVED_MS},-1250,{CHECKED_MS}\r\n"
        f"1,{SECOND_ID},30074,,{OBSERVED_MS},-1250,{CHECKED_MS}\r\n".encode()
    )

    read = read_observations(path)

    assert [o.route_id for o in read.observations] == ["Brn", None]


def test_a_clock_check_at_the_moment_of_the_tap_is_read(tmp_path: Path) -> None:
    read = read_observations(_write(tmp_path, _row(checked_ms=str(OBSERVED_MS))))

    assert read.observations[0].clock_checked_at == read.observations[0].observed_at


def test_a_clock_check_after_the_tap_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, _row(checked_ms=str(OBSERVED_MS + 1)))

    with pytest.raises(
        InvalidObservationsError, match=r"line 2: clock_checked_utc_ms \d+ is after"
    ):
        read_observations(path)
