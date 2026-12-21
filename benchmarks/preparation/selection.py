"""Load pinned dataset rows and select authorized replay tasks."""

import hashlib
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from benchmarks.loaders import halumem, stale
from benchmarks.preparation.export import PreparedCase, export_case
from benchmarks.preparation.manifest import Manifest


@contextmanager
def verified_dataset(manifest: Manifest, dataset: Path) -> Iterator[BinaryIO]:
    """Open the pinned source and verify its size and digest before parsing.

    The trusted caller supplies the local path and owns the file lifecycle.
    The yielded handle refers to the same file that was verified.
    """
    with dataset.open("rb") as source:
        if (
            os.fstat(source.fileno()).st_size != manifest.bytes
            or hashlib.file_digest(source, "sha256").hexdigest()
            != manifest.dataset.digest
        ):
            raise ValueError(
                "Dataset size or SHA-256 differs from the manifest"
            )
        source.seek(0)
        yield source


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
    cases = load_selection(
        manifest, dataset, selection, export_labels=export_labels
    )
    destination.mkdir(mode=0o700)
    return {
        task.task_id: export_case(destination, manifest, history, task, labels)
        for history, task, labels in cases
    }


def load_selection(
    manifest: Manifest,
    dataset: Path,
    selection: tuple[str, ...],
    *,
    export_labels: bool,
) -> list[halumem.LoadedCase]:
    """Read each admitted history prefix with the same pinned format loader."""
    if (
        not selection
        or len(set(selection)) != len(selection)
        or not set(selection) <= set(manifest.task_ids)
    ):
        raise ValueError("Choose a task from the pinned manifest")
    with verified_dataset(manifest, dataset) as source:
        if manifest.format == "stale":
            cases = stale.load_cases(
                source,
                manifest.dataset,
                selection,
                manifest.max_sessions,
                manifest.session_count,
                export_labels=export_labels,
            )
        else:
            selectors = tuple(map(halumem.parse_selector, selection))
            rows = halumem.read_rows(
                source, {history_id for history_id, _, _ in selectors}
            )
            cases = [
                halumem.load_case(
                    manifest.dataset,
                    rows[selector[0]],
                    selector,
                    manifest.max_sessions,
                    export_labels=export_labels,
                )
                for selector in selectors
            ]
    return cases


def prepare_history(
    manifest: Manifest, dataset: Path, selector: str, destination: Path
) -> PreparedCase:
    """Use the original selection cutoff without exporting a probe or a label."""
    ((history, task, _),) = load_selection(
        manifest, dataset, (selector,), export_labels=False
    )
    if len(history.sessions) != task.session_count:
        raise ValueError("The selected history has a different session cutoff")
    return export_case(destination, manifest, history, None, None)
