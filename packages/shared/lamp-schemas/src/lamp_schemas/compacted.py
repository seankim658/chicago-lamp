"""The columns of each feed's compacted file, one row per entry of a response, such as a ping.

A row starts with where its entry came from, then any values it takes from the
rest of its response, then one column per field CTA documents for the entry,
named as CTA names it. A GTFS-Realtime field is named by its path within its
message, with dots written as underscores, and an enum holds its value's name.
Values stay as CTA sent them, and times stay Chicago local text, since a
converted time would hide which hour was meant when the clocks go back. A ping
also carries the instant of its time stamp in UTC, worked out once here so
every later stage reads the same instant. Fields CTA adds later go in
extra_fields, so the columns of every date's file stay the same.
"""

from dataclasses import dataclass

from .columns import Column, ColumnType
from .feeds import Feed

POLL_TIME = Column("poll_time_utc", ColumnType.TIMESTAMP)
RAW_PATH = Column("raw_path", ColumnType.TEXT)
EXTRA_FIELDS = Column("extra_fields", ColumnType.JSON)


@dataclass(frozen=True)
class CompactedTable:
    feed: Feed
    response_columns: tuple[Column, ...]
    fields: tuple[Column, ...]
    # A ping's time stamp as a UTC instant, for a feed whose rows are pings.
    instant: Column | None = None

    @property
    def columns(self) -> tuple[Column, ...]:
        """Every column of the file, in order."""
        instant = () if self.instant is None else (self.instant,)
        return (
            POLL_TIME,
            RAW_PATH,
            *self.response_columns,
            *self.fields,
            *instant,
            EXTRA_FIELDS,
        )


def _text(*names: str) -> tuple[Column, ...]:
    return tuple(Column(name, ColumnType.TEXT) for name in names)


BUS_VEHICLE_TABLE = CompactedTable(
    feed=Feed.BUS_VEHICLES,
    response_columns=(),
    fields=(
        *_text("vid", "tmstmp", "lat", "lon", "hdg"),
        Column("pid", ColumnType.INTEGER),
        *_text("rt", "des"),
        Column("pdist", ColumnType.INTEGER),
        Column("dly", ColumnType.BOOLEAN),
        *_text("tatripid", "origtatripno", "tablockid", "zone"),
        Column("mode", ColumnType.INTEGER),
        *_text("psgld"),
        Column("stst", ColumnType.INTEGER),
        *_text("stsd"),
    ),
    instant=Column("tmstmp_utc", ColumnType.TIMESTAMP),
)

# A train's line is the name of the route entry it is listed under, and tmst is
# when Train Tracker built the response.
TRAIN_POSITION_TABLE = CompactedTable(
    feed=Feed.TRAIN_POSITIONS,
    response_columns=_text("line", "tmst"),
    fields=_text(
        "rn",
        "destSt",
        "destNm",
        "trDr",
        "nextStaId",
        "nextStpId",
        "nextStaNm",
        "prdt",
        "arrT",
        "isApp",
        "isDly",
        "flags",
        "lat",
        "lon",
        "heading",
    ),
    instant=Column("prdt_utc", ColumnType.TIMESTAMP),
)

# Which of its pattern's point lists a pattern row's point is listed in, by
# CTA's name for the list.
POINT_LIST = Column("point_list", ColumnType.TEXT)

# A pattern row is one point of the pattern, a stop or a waypoint between
# stops, and carries its pattern's fields. Only stops have stpid and stpnm. A
# detour's pattern has a dtrid and lists its detour's points in dtrpt, beside
# its own points in pt.
BUS_PATTERN_TABLE = CompactedTable(
    feed=Feed.BUS_PATTERNS,
    response_columns=(
        Column("pid", ColumnType.INTEGER),
        Column("ln", ColumnType.DOUBLE),
        *_text("rtdir", "dtrid"),
        POINT_LIST,
    ),
    fields=(
        Column("seq", ColumnType.INTEGER),
        Column("lat", ColumnType.DOUBLE),
        Column("lon", ColumnType.DOUBLE),
        *_text("typ", "stpid", "stpnm"),
        Column("pdist", ColumnType.DOUBLE),
    ),
)

BUS_ROUTE_TABLE = CompactedTable(
    feed=Feed.BUS_ROUTES,
    response_columns=(),
    fields=_text("rt", "rtnm", "rtclr", "rtdd"),
)

# A row is one entity of the response that holds a vehicle position. The
# fields are every single-valued field the GTFS-Realtime specification gives a
# vehicle position, in its order. Repeated fields, such as the details of each
# carriage, go in extra_fields.
GTFSRT_VEHICLE_POSITION_TABLE = CompactedTable(
    feed=Feed.GTFSRT_VEHICLE_POSITIONS,
    response_columns=(Column("header_timestamp", ColumnType.INTEGER),),
    fields=(
        *_text(
            "id",
            "trip_trip_id",
            "trip_route_id",
        ),
        Column("trip_direction_id", ColumnType.INTEGER),
        *_text(
            "trip_start_time",
            "trip_start_date",
            "trip_schedule_relationship",
            "trip_modified_trip_modifications_id",
            "trip_modified_trip_affected_trip_id",
            "trip_modified_trip_start_time",
            "trip_modified_trip_start_date",
            "vehicle_id",
            "vehicle_label",
            "vehicle_license_plate",
            "vehicle_wheelchair_accessible",
        ),
        Column("position_latitude", ColumnType.DOUBLE),
        Column("position_longitude", ColumnType.DOUBLE),
        Column("position_bearing", ColumnType.DOUBLE),
        Column("position_odometer", ColumnType.DOUBLE),
        Column("position_speed", ColumnType.DOUBLE),
        Column("current_stop_sequence", ColumnType.INTEGER),
        *_text("stop_id", "current_status"),
        Column("timestamp", ColumnType.INTEGER),
        *_text("congestion_level", "occupancy_status"),
        Column("occupancy_percentage", ColumnType.INTEGER),
    ),
    instant=Column("timestamp_utc", ColumnType.TIMESTAMP),
)

# A row is one entity of the response, of any kind, such as a trip update or a
# detour's shape. The fields are the single-valued fields of a trip update's
# trip and vehicle, and its time stamp and delay. Stop time updates, and every
# entity that is not a trip update, go in extra_fields.
GTFSRT_TRIP_UPDATE_TABLE = CompactedTable(
    feed=Feed.GTFSRT_TRIP_UPDATES,
    response_columns=(Column("header_timestamp", ColumnType.INTEGER),),
    fields=(
        *_text("id", "trip_trip_id", "trip_route_id"),
        Column("trip_direction_id", ColumnType.INTEGER),
        *_text(
            "trip_start_time",
            "trip_start_date",
            "trip_schedule_relationship",
            "trip_modified_trip_modifications_id",
            "trip_modified_trip_affected_trip_id",
            "trip_modified_trip_start_time",
            "trip_modified_trip_start_date",
            "vehicle_id",
            "vehicle_label",
            "vehicle_license_plate",
            "vehicle_wheelchair_accessible",
        ),
        Column("timestamp", ColumnType.INTEGER),
        Column("delay", ColumnType.INTEGER),
    ),
    instant=Column("timestamp_utc", ColumnType.TIMESTAMP),
)
