from lamp_storage import S3Settings
from pydantic import DirectoryPath


class CompactSettings(S3Settings):
    """Settings for compaction, which also needs a local folder for its temporary files."""

    lamp_compact_work_dir: DirectoryPath
