import json

import pytest
from lamp_compact.errors import InvalidRowError
from lamp_compact.rows import read_rows
from lamp_schemas import (
    BUS_PATTERN_TABLE,
    BUS_VEHICLE_TABLE,
    EXTRA_FIELDS,
    TRAIN_POSITION_TABLE,
    CompactedTable,
    Feed,
)

# Hand-written pings in the shape CTA documents, holding no CTA data.
BUS = {
    "vid": "1001",
    "tmstmp": "20261101 01:30:15",
    "lat": "41.88",
    "lon": "-87.63",
    "hdg": "90",
    "pid": 501,
    "rt": "X1",
    "des": "Example Terminal",
    "pdist": 1200,
    "dly": False,
    "tatripid": "700",
    "origtatripno": "800",
    "tablockid": "X1 -1",
    "zone": "",
    "mode": 1,
    "psgld": "HALF_EMPTY",
    "stst": 3600,
    "stsd": "2026-10-31",
}
# A stop and a waypoint, in the shape getpatterns sends them.
PATTERN = {"pid": 5021, "ln": 23749.0, "rtdir": "Eastbound"}
DETOUR = {"pid": 502468, "ln": 89371.52, "rtdir": "Southbound", "dtrid": "D-0001"}
STOP = {
    "seq": 1,
    "lat": 41.848053000001,
    "lon": -87.80919,
    "typ": "S",
    "stpid": "6968",
    "stpnm": "Example Mall",
    "pdist": 0.0,
}
WAYPOINT = {"seq": 2, "lat": 41.84813, "lon": -87.80919, "typ": "W", "pdist": 0.0}
ROUTE = {"rt": "X9", "rtnm": "Example Express", "rtclr": "#336633", "rtdd": "X9"}
TRAIN = {
    "rn": "901",
    "destSt": "30001",
    "destNm": "Example",
    "trDr": "1",
    "nextStaId": "40001",
    "nextStpId": "30002",
    "nextStaNm": "Sample",
    "prdt": "2026-11-01T01:30:15",
    "arrT": "2026-11-01T01:32:15",
    "isApp": "0",
    "isDly": "0",
    "flags": None,
    "lat": "41.88",
    "lon": "-87.63",
    "heading": "90",
}


def read_columns(table: CompactedTable) -> list[str]:
    """The columns read from a response, which leave out where it came from and its instant."""
    columns = (*table.response_columns, *table.fields, EXTRA_FIELDS)
    return [column.name for column in columns]


def bustime(**response: object) -> bytes:
    return json.dumps({"bustime-response": response}).encode()


def ctatt(*routes: object, tmst: object = "2026-11-01T01:30:20") -> bytes:
    body = {"ctatt": {"tmst": tmst, "errCd": "0", "errNm": None, "route": list(routes)}}
    return json.dumps(body).encode()


def test_a_bus_ping_keeps_every_documented_field_as_cta_sent_it() -> None:
    [row] = read_rows(Feed.BUS_VEHICLES, bustime(vehicle=[BUS]))

    assert row == {**BUS, "extra_fields": None}
    assert list(row) == read_columns(BUS_VEHICLE_TABLE)


def test_a_lone_bus_ping_sent_as_an_object_is_read_like_a_list_of_one() -> None:
    rows = read_rows(Feed.BUS_VEHICLES, bustime(vehicle=BUS))

    assert [row["vid"] for row in rows] == ["1001"]


def test_a_bus_response_with_only_no_data_errors_has_no_rows() -> None:
    body = bustime(error=[{"rt": "X1", "msg": "No data found for parameter"}])

    assert read_rows(Feed.BUS_VEHICLES, body) == []


def test_fields_cta_adds_go_to_extra_fields_and_missing_fields_are_null() -> None:
    ping = {key: value for key, value in BUS.items() if key != "psgld"}
    ping["newField"] = {"nested": [1, 2]}

    [row] = read_rows(Feed.BUS_VEHICLES, bustime(vehicle=[ping]))

    assert row["psgld"] is None
    assert row["extra_fields"] == {"newField": {"nested": [1, 2]}}


@pytest.mark.parametrize(
    ("field", "value", "kind"),
    [("pdist", "1200", "integer"), ("dly", "false", "boolean"), ("vid", 1001, "text")],
)
def test_a_documented_field_of_the_wrong_type_names_the_ping_field_and_value(
    field: str, value: object, kind: str
) -> None:
    second = {**BUS, field: value}

    with pytest.raises(InvalidRowError) as raised:
        read_rows(Feed.BUS_VEHICLES, bustime(vehicle=[BUS, second]))

    assert str(raised.value) == (f"vehicle 1 field {field} must be {kind} or null, got {value!r}")


def test_a_true_or_false_is_not_taken_for_an_integer() -> None:
    with pytest.raises(InvalidRowError, match="field pid must be integer"):
        read_rows(Feed.BUS_VEHICLES, bustime(vehicle=[{**BUS, "pid": True}]))


def test_every_train_row_carries_its_line_and_the_response_time() -> None:
    other = {**TRAIN, "rn": "902"}
    body = ctatt({"@name": "red", "train": [TRAIN, other]}, {"@name": "g", "train": TRAIN})

    rows = read_rows(Feed.TRAIN_POSITIONS, body)

    assert [(row["line"], row["rn"]) for row in rows] == [
        ("red", "901"),
        ("red", "902"),
        ("g", "901"),
    ]
    assert {row["tmst"] for row in rows} == {"2026-11-01T01:30:20"}
    assert rows[0] == {"line": "red", "tmst": "2026-11-01T01:30:20", **TRAIN, "extra_fields": None}
    assert list(rows[0]) == read_columns(TRAIN_POSITION_TABLE)


def test_a_line_with_no_trains_has_no_rows() -> None:
    body = ctatt({"@name": "y"}, {"@name": "p", "train": []})

    assert read_rows(Feed.TRAIN_POSITIONS, body) == []


def test_a_train_field_sent_as_a_number_stops_the_response() -> None:
    body = ctatt({"@name": "red", "train": [{**TRAIN, "isApp": 0}]})

    with pytest.raises(InvalidRowError, match="train 0 field isApp must be text or null, got 0"):
        read_rows(Feed.TRAIN_POSITIONS, body)


@pytest.mark.parametrize(
    ("feed", "body", "message"),
    [
        (Feed.BUS_VEHICLES, b"<xml/>", "body is not JSON"),
        (Feed.BUS_VEHICLES, b'{"other": {}}', "bustime-response must be an object"),
        (Feed.BUS_VEHICLES, bustime(vehicle=["1001"]), "vehicle entry must be an object"),
        (Feed.TRAIN_POSITIONS, ctatt({"@name": 7}), "route.@name must be text or null, got 7"),
        (Feed.TRAIN_POSITIONS, ctatt(tmst=20261101), "ctatt.tmst must be text or null"),
        (Feed.BUS_PATTERNS, bustime(ptr=[{"pid": 1, "pt": 5}]), "pt entry must be an object"),
        (Feed.GTFSRT_SERVICE_ALERTS, b"{}", "gtfsrt_service_alerts has no row reader"),
    ],
)
def test_a_response_of_the_wrong_shape_says_what_was_wrong(
    feed: Feed, body: bytes, message: str
) -> None:
    with pytest.raises(InvalidRowError, match=message):
        read_rows(feed, body)


def test_each_pattern_point_is_a_row_carrying_its_pattern() -> None:
    body = bustime(ptr=[{**PATTERN, "pt": [STOP, WAYPOINT]}])

    rows = read_rows(Feed.BUS_PATTERNS, body)

    regular = {**PATTERN, "dtrid": None, "point_list": "pt"}
    assert rows == [
        {**regular, **STOP, "extra_fields": None},
        {**regular, **WAYPOINT, "stpid": None, "stpnm": None, "extra_fields": None},
    ]
    assert list(rows[0]) == read_columns(BUS_PATTERN_TABLE)


def test_a_pattern_with_no_points_still_has_a_row() -> None:
    [row] = read_rows(Feed.BUS_PATTERNS, bustime(ptr={**PATTERN, "pt": []}))

    assert row["pid"] == PATTERN["pid"]
    assert row["point_list"] is None
    assert row["seq"] is None


def test_a_detours_points_follow_its_own_points_and_carry_its_dtrid() -> None:
    body = bustime(ptr=[{**DETOUR, "pt": [STOP, WAYPOINT], "dtrpt": [STOP]}])

    rows = read_rows(Feed.BUS_PATTERNS, body)

    assert [(row["point_list"], row["seq"]) for row in rows] == [("pt", 1), ("pt", 2), ("dtrpt", 1)]
    assert {row["dtrid"] for row in rows} == {"D-0001"}
    assert all(row["extra_fields"] is None for row in rows)


def test_a_detour_with_only_detour_points_keeps_them() -> None:
    rows = read_rows(Feed.BUS_PATTERNS, bustime(ptr={**DETOUR, "dtrpt": [STOP, WAYPOINT]}))

    assert [(row["point_list"], row["seq"]) for row in rows] == [("dtrpt", 1), ("dtrpt", 2)]


def test_a_detour_point_of_the_wrong_type_names_its_list() -> None:
    body = bustime(ptr=[{**DETOUR, "pt": [STOP], "dtrpt": [STOP, {**WAYPOINT, "seq": "2"}]}])

    with pytest.raises(InvalidRowError, match="pattern 0 dtrpt point 1 field seq must be integer"):
        read_rows(Feed.BUS_PATTERNS, body)


def test_a_dtrid_that_is_not_text_stops_the_response() -> None:
    body = bustime(ptr=[{**DETOUR, "dtrid": 7, "pt": [STOP]}])

    with pytest.raises(InvalidRowError, match="pattern 0 field dtrid must be text or null"):
        read_rows(Feed.BUS_PATTERNS, body)


def test_new_fields_of_a_pattern_and_of_its_points_share_extra_fields() -> None:
    point = {**STOP, "newPointField": 1}
    body = bustime(ptr=[{**PATTERN, "newPatternField": "P1", "pt": [point]}])

    [row] = read_rows(Feed.BUS_PATTERNS, body)

    assert row["extra_fields"] == {"newPatternField": "P1", "newPointField": 1}


@pytest.mark.parametrize("point_list", ["pt", "dtrpt"])
def test_a_new_field_on_both_a_pattern_and_its_point_stops_the_response(point_list: str) -> None:
    point = {**STOP, "newField": "N2"}
    body = bustime(ptr=[{**DETOUR, "newField": "N1", point_list: [point]}])

    with pytest.raises(
        InvalidRowError, match=f"{point_list} point 0 and its pattern both have the new field"
    ):
        read_rows(Feed.BUS_PATTERNS, body)


@pytest.mark.parametrize(
    ("value", "accepted"),
    [(0.5, True), (0, True), (None, True), ("0.5", False), (True, False)],
    ids=["decimal", "whole number", "null", "text", "true"],
)
def test_a_decimal_field_takes_any_json_number(value: object, accepted: bool) -> None:
    body = bustime(ptr=[{**PATTERN, "pt": [{**STOP, "pdist": value}]}])

    if accepted:
        [row] = read_rows(Feed.BUS_PATTERNS, body)
        assert row["pdist"] == value
    else:
        with pytest.raises(InvalidRowError, match="field pdist must be double or null"):
            read_rows(Feed.BUS_PATTERNS, body)


def test_a_pattern_field_of_the_wrong_type_names_the_pattern() -> None:
    body = bustime(ptr=[{**PATTERN, "pid": "5021", "pt": [STOP]}])

    with pytest.raises(InvalidRowError, match="pattern 0 field pid must be integer or null"):
        read_rows(Feed.BUS_PATTERNS, body)


def test_each_route_is_a_row_with_route_numbers_kept_as_text() -> None:
    rows = read_rows(Feed.BUS_ROUTES, bustime(routes=[ROUTE, {**ROUTE, "rt": "1"}]))

    assert [row["rt"] for row in rows] == ["X9", "1"]
    assert rows[0] == {**ROUTE, "extra_fields": None}
