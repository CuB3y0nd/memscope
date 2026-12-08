"""Load pinned dataset rows and select authorized replay tasks."""

import hashlib
import json
from pathlib import Path

from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.schema import History
from benchmarks.loaders import locomo, longmemeval
from benchmarks.preparation.export import PreparedCase, export_case
from benchmarks.preparation.manifest import Manifest


def prepare_cases(
    manifest: Manifest,
    dataset: Path,
    destination: Path,
    selection: tuple[str, ...],
    *,
    export_labels: bool,
) -> dict[str, PreparedCase]:
    """Emit one mountable input per task, with mapping and labels kept apart.

    Args:
        manifest: Pinned workload definition.
        dataset: Source file verified against the manifest.
        destination: New directory for the prepared batch.
        selection: Task selectors permitted by the manifest.
        export_labels: Whether to save evaluation inputs on the trusted side.

    Returns:
        Paths to the prepared inputs and provenance keyed by task selector.

    Raises:
        ValueError: The selection or dataset violates the manifest.
    """
    if not selection or not set(selection) <= set(manifest.task_ids):
        raise ValueError("Choose a task from the pinned manifest")
    with dataset.open("rb") as source:
        if (
            dataset.stat().st_size != manifest.bytes
            or hashlib.file_digest(source, "sha256").hexdigest()
            != manifest.dataset.digest
        ):
            raise ValueError(
                "Dataset size or SHA-256 differs from the manifest"
            )
        source.seek(0)
        entries = items(json.load(source))
    column = "question_id" if manifest.format == "longmemeval" else "sample_id"
    rows = {text(row[column]): row for row in map(record, entries)}
    if len(rows) != len(entries):
        raise ValueError("Dataset contains duplicate original record IDs")

    normalized: dict[str, History] = {}
    prepared: dict[str, PreparedCase] = {}
    destination.mkdir(mode=0o700)
    for selector in selection:
        source_id, _, task_index = selector.partition("#")
        row = rows[source_id]
        if manifest.format == "locomo":
            if source_id not in normalized:
                normalized[source_id] = locomo.load_history(
                    manifest.dataset, row
                )
            history = normalized[source_id]
            index = int(task_index)
            task = locomo.load_task(history, row, index)
            labels = record(items(row["qa"])[index])
        else:
            history = longmemeval.load_history(manifest.dataset, row)
            task = longmemeval.load_task(history, row)
            labels = row
        if not 0 < task.session_count <= manifest.max_sessions:
            raise ValueError(
                f"{selector}: history prefix exceeds the manifest budget"
            )
        prepared[selector] = export_case(
            destination,
            manifest,
            history,
            task,
            labels if export_labels else None,
        )
    return prepared
