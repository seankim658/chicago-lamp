import pytest
from lamp_schemas import (
    BUS_PATTERN_TABLE,
    BUS_ROUTE_TABLE,
    BUS_VEHICLE_TABLE,
    EXTRA_FIELDS,
    POLL_TIME,
    RAW_PATH,
    TRAIN_POSITION_TABLE,
    Column,
    ColumnType,
    CompactedTable,
    Feed,
)

TABLES = [BUS_VEHICLE_TABLE, TRAIN_POSITION_TABLE, BUS_PATTERN_TABLE, BUS_ROUTE_TABLE]


@pytest.mark.parametrize("table", TABLES, ids=lambda table: table.feed.value)
def test_every_column_name_is_used_once(table: CompactedTable) -> None:
    names = [column.name for column in table.columns]

    assert len(names) == len(set(names))


@pytest.mark.parametrize("table", TABLES, ids=lambda table: table.feed.value)
def test_rows_start_with_their_source_and_end_with_extra_fields(table: CompactedTable) -> None:
    assert table.columns[:2] == (POLL_TIME, RAW_PATH)
    assert table.columns[-1] == EXTRA_FIELDS


def test_bus_fields_keep_the_types_cta_sends() -> None:
    types = {column.name: column.type for column in BUS_VEHICLE_TABLE.fields}

    assert types["tmstmp"] is ColumnType.TEXT
    assert types["lat"] is ColumnType.TEXT
    assert types["pid"] is ColumnType.INTEGER
    assert types["pdist"] is ColumnType.INTEGER
    assert types["dly"] is ColumnType.BOOLEAN


def test_train_rows_carry_their_line_and_response_time_before_the_train_fields() -> None:
    names = [column.name for column in TRAIN_POSITION_TABLE.columns]

    assert names[2:5] == ["line", "tmst", "rn"]
    assert all(column.type is ColumnType.TEXT for column in TRAIN_POSITION_TABLE.fields)


def test_each_table_names_its_own_feed() -> None:
    assert [table.feed for table in TABLES] == [
        Feed.BUS_VEHICLES,
        Feed.TRAIN_POSITIONS,
        Feed.BUS_PATTERNS,
        Feed.BUS_ROUTES,
    ]


def test_pattern_rows_carry_their_pattern_and_point_list_before_the_point_fields() -> None:
    names = [column.name for column in BUS_PATTERN_TABLE.columns]

    assert names[2:8] == ["pid", "ln", "rtdir", "dtrid", "point_list", "seq"]


def test_pattern_distances_and_places_are_decimal_numbers() -> None:
    columns = (*BUS_PATTERN_TABLE.response_columns, *BUS_PATTERN_TABLE.fields)
    types = {column.name: column.type for column in columns}

    assert types["pid"] is ColumnType.INTEGER
    assert types["seq"] is ColumnType.INTEGER
    assert {types[name] for name in ("ln", "lat", "lon", "pdist")} == {ColumnType.DOUBLE}


def test_route_fields_are_all_text() -> None:
    assert all(column.type is ColumnType.TEXT for column in BUS_ROUTE_TABLE.fields)


@pytest.mark.parametrize(
    ("table", "name"),
    [(BUS_VEHICLE_TABLE, "tmstmp_utc"), (TRAIN_POSITION_TABLE, "prdt_utc")],
    ids=["bus_vehicles", "train_positions"],
)
def test_ping_rows_carry_their_utc_instant_just_before_extra_fields(
    table: CompactedTable, name: str
) -> None:
    assert table.instant == Column(name, ColumnType.TIMESTAMP)
    assert table.columns[-2] == table.instant


@pytest.mark.parametrize("table", [BUS_PATTERN_TABLE, BUS_ROUTE_TABLE], ids=["patterns", "routes"])
def test_rows_that_are_not_pings_have_no_instant(table: CompactedTable) -> None:
    assert table.instant is None
    assert table.columns[-1] == EXTRA_FIELDS


def test_every_column_type_has_a_duckdb_type_and_timestamps_keep_their_zone() -> None:
    types = {kind: kind.duckdb_type for kind in ColumnType}

    assert types[ColumnType.TIMESTAMP] == "TIMESTAMPTZ"
    assert len(set(types.values())) == len(types)
