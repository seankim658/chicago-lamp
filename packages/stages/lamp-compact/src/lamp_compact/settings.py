from pathlib import Path

from lamp_storage import S3Settings
from pydantic import DirectoryPath, Field

from .duck import DEFAULT_MEMORY_LIMIT_MB

# Below this DuckDB spills so often that a date of bus pings takes far longer.
MIN_MEMORY_LIMIT_MB = 100


class CompactSettings(S3Settings):
    """Settings for compaction, which also needs local folders for its temporary and state files."""

    lamp_compact_work_dir: DirectoryPath
    lamp_compact_state_file: Path
    lamp_compact_memory_limit_mb: int = Field(
        default=DEFAULT_MEMORY_LIMIT_MB, ge=MIN_MEMORY_LIMIT_MB
    )
    lamp_batch_lock_file: Path | None = None
