from pathlib import Path

from lamp_storage import S3Settings
from pydantic import DirectoryPath, Field

# Two collection dates of bus pings fit in this with room for the collector on
# a small host, and DuckDB spills the rest to the work folder.
DEFAULT_MEMORY_LIMIT_MB = 400
# Below this DuckDB spills so often that a service date takes far longer.
MIN_MEMORY_LIMIT_MB = 100


class InferSettings(S3Settings):
    """Settings for inference, which also needs local folders for its temporary and state files."""

    lamp_infer_work_dir: DirectoryPath
    lamp_infer_state_file: Path
    lamp_infer_memory_limit_mb: int = Field(default=DEFAULT_MEMORY_LIMIT_MB, ge=MIN_MEMORY_LIMIT_MB)
    lamp_batch_lock_file: Path | None = None
