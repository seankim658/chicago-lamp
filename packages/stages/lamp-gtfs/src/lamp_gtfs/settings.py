from pathlib import Path

from lamp_storage import S3Settings
from pydantic import DirectoryPath


class GtfsSettings(S3Settings):
    """Settings every command reads, with the batch lock it holds while it runs, if any."""

    lamp_batch_lock_file: Path | None = None


class FetchSettings(GtfsSettings):
    """Settings for a fetch, which also keeps what it found in a local folder."""

    lamp_gtfs_state_dir: DirectoryPath
