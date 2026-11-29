import json

import pytest
from lamp_compact.pings import InvalidPingError, read_pings
from lamp_schemas import BUS_VEHICLE_TABLE, TRAIN_POSITION_TABLE, Feed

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


def bustime(**response: object) -> bytes:
    return json.dumps({"bustime-response": response}).encode()


def ctatt(*routes: object, tmst: object = "2026-11-01T01:30:20") -> bytes:
    body = {"ctatt": {"tmst": tmst, "errCd": "0", "errNm": None, "route": list(routes)}}
    return json.dumps(body).encode()


def test_a_bus_ping_keeps_every_documented_field_as_cta_sent_it() -> None:
    [row] = read_pings(Feed.BUS_VEHICLES, bustime(vehicle=[BUS]))

    assert row == {**BUS, "extra_fields": None}
    assert list(row) == [column.name for column in BUS_VEHICLE_TABLE.columns[2:]]


def test_a_lone_bus_ping_sent_as_an_object_is_read_like_a_list_of_one() -> None:
    rows = read_pings(Feed.BUS_VEHICLES, bustime(vehicle=BUS))

    assert [row["vid"] for row in rows] == ["1001"]


def test_a_bus_response_with_only_no_data_errors_has_no_rows() -> None:
    body = bustime(error=[{"rt": "X1", "msg": "No data found for parameter"}])

    assert read_pings(Feed.BUS_VEHICLES, body) == []


def test_fields_cta_adds_go_to_extra_fields_and_missing_fields_are_null() -> None:
    ping = {key: value for key, value in BUS.items() if key != "psgld"}
    ping["newField"] = {"nested": [1, 2]}

    [row] = read_pings(Feed.BUS_VEHICLES, bustime(vehicle=[ping]))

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

    with pytest.raises(InvalidPingError) as raised:
        read_pings(Feed.BUS_VEHICLES, bustime(vehicle=[BUS, second]))

    assert str(raised.value) == (f"vehicle 1 field {field} must be {kind} or null, got {value!r}")


def test_a_true_or_false_is_not_taken_for_an_integer() -> None:
    with pytest.raises(InvalidPingError, match="field pid must be integer"):
        read_pings(Feed.BUS_VEHICLES, bustime(vehicle=[{**BUS, "pid": True}]))


def test_every_train_row_carries_its_line_and_the_response_time() -> None:
    other = {**TRAIN, "rn": "902"}
    body = ctatt({"@name": "red", "train": [TRAIN, other]}, {"@name": "g", "train": TRAIN})

    rows = read_pings(Feed.TRAIN_POSITIONS, body)

    assert [(row["line"], row["rn"]) for row in rows] == [
        ("red", "901"),
        ("red", "902"),
        ("g", "901"),
    ]
    assert {row["tmst"] for row in rows} == {"2026-11-01T01:30:20"}
    assert rows[0] == {"line": "red", "tmst": "2026-11-01T01:30:20", **TRAIN, "extra_fields": None}
    assert list(rows[0]) == [column.name for column in TRAIN_POSITION_TABLE.columns[2:]]


def test_a_line_with_no_trains_has_no_rows() -> None:
    body = ctatt({"@name": "y"}, {"@name": "p", "train": []})

    assert read_pings(Feed.TRAIN_POSITIONS, body) == []


def test_a_train_field_sent_as_a_number_stops_the_response() -> None:
    body = ctatt({"@name": "red", "train": [{**TRAIN, "isApp": 0}]})

    with pytest.raises(InvalidPingError, match="train 0 field isApp must be text or null, got 0"):
        read_pings(Feed.TRAIN_POSITIONS, body)


@pytest.mark.parametrize(
    ("feed", "body", "message"),
    [
        (Feed.BUS_VEHICLES, b"<xml/>", "body is not JSON"),
        (Feed.BUS_VEHICLES, b'{"other": {}}', "bustime-response must be an object"),
        (Feed.BUS_VEHICLES, bustime(vehicle=["1001"]), "vehicle entry must be an object"),
        (Feed.TRAIN_POSITIONS, ctatt({"@name": 7}), "route.@name must be text or null, got 7"),
        (Feed.TRAIN_POSITIONS, ctatt(tmst=20261101), "ctatt.tmst must be text or null"),
        (Feed.BUS_PATTERNS, b"{}", "bus_patterns has no ping reader"),
    ],
)
def test_a_response_of_the_wrong_shape_says_what_was_wrong(
    feed: Feed, body: bytes, message: str
) -> None:
    with pytest.raises(InvalidPingError, match=message):
        read_pings(feed, body)
