"""Where the schedule archive keeps the tables of each GTFS version, for stages that read them."""

GTFS_TABLES_PREFIX = "gtfs/tables/"


def gtfs_table_key(sha256: str, table: str) -> str:
    """The Parquet table of one GTFS file, such as trips, in the version with this SHA-256."""
    return f"{GTFS_TABLES_PREFIX}{sha256}/{table}.parquet"
