"""Load a frozen dataset selection and replay budget."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from benchmarks.inputs.json_fields import integer, items, record, text
from benchmarks.inputs.schema import DatasetRef


@dataclass(frozen=True)
class Manifest:
    """Frozen source, task selection, and resource limits for a replay.

    Attributes:
        dataset: Identity and checksum of the original data.
        format: Loader for the source structure.
        file: Local filename expected for the pinned source.
        bytes: Exact size of the original file.
        split: Named workload partition.
        task_ids: Allowed source task selectors.
        max_sessions: Maximum session count permitted per prepared task.
        timeout_seconds: Launcher budget for one replay.
    """

    dataset: DatasetRef
    format: Literal["longmemeval", "locomo"]
    file: str
    bytes: int
    split: str
    task_ids: tuple[str, ...]
    max_sessions: int
    timeout_seconds: int


def load_manifest(path: Path) -> Manifest:
    """Read one frozen development or evaluation selection.

    Args:
        path: File containing the pinned dataset and replay limits.

    Returns:
        A validated dataset selection and its execution budget.

    Raises:
        ValueError: A field has an unsupported value or a limit is invalid.
    """
    with path.open(encoding="utf-8") as source:
        fields = record(json.load(source))
    raw_format = text(fields["format"])
    if raw_format == "longmemeval":
        data_format: Literal["longmemeval", "locomo"] = "longmemeval"
    elif raw_format == "locomo":
        data_format = "locomo"
    else:
        raise ValueError(f"Unsupported benchmark format {raw_format}")
    task_ids = tuple(map(text, items(fields["task_ids"])))
    file = text(fields["file"])
    byte_count = integer(fields["bytes"])
    max_sessions = integer(fields["max_sessions"])
    timeout_seconds = integer(fields["timeout_seconds"])
    if not (
        file == Path(file).name
        and 0 < byte_count <= 512 * 1024 * 1024
        and 0 < max_sessions
        and 0 < timeout_seconds
        and task_ids
        and len(set(task_ids)) == len(task_ids)
    ):
        raise ValueError("Invalid manifest inputs or replay budget")
    return Manifest(
        DatasetRef(
            text(fields["dataset"]),
            text(fields["revision"]),
            text(fields["variant"]),
            text(fields["sha256"]),
        ),
        data_format,
        file,
        byte_count,
        text(fields["split"]),
        task_ids,
        max_sessions,
        timeout_seconds,
    )
