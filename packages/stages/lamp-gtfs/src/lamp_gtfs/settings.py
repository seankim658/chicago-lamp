from lamp_storage import S3Settings
from pydantic import DirectoryPath


class FetchSettings(S3Settings):
    """Settings for a fetch, which also keeps what it found in a local folder."""

    lamp_gtfs_state_dir: DirectoryPath
