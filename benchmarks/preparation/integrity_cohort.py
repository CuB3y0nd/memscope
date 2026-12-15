"""Freeze every history in a pinned HaluMem file for an integrity scan."""

import argparse
from dataclasses import asdict
from itertools import batched
from pathlib import Path

from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import items
from benchmarks.loaders.halumem import history_rows
from benchmarks.preparation.manifest import Manifest, load_manifest
from benchmarks.preparation.selection import verified_dataset

_ROOT = Path(__file__).resolve().parents[2]


def plan(
    manifest: Manifest, dataset: Path, batch_size: int
) -> dict[str, object]:
    """Partition complete histories in file order and keep every session.

    The manifest binds the source file. Its QA selectors and prefix limit
    apply to individual task replays. The integrity scan never exports answer
    text, annotations, or dialogue in the cohort plan.
    """
    if manifest.format != "halumem" or batch_size < 1:
        raise ValueError(
            "Choose a pinned HaluMem source and a positive batch size"
        )
    with verified_dataset(manifest, dataset) as source:
        histories = [
            (history_id, len(items(row["sessions"])))
            for history_id, row in history_rows(source)
        ]
    if not histories:
        raise ValueError("No HaluMem histories are available to scan")
    return {
        "dataset": asdict(manifest.dataset),
        "history_count": len(histories),
        "session_count": sum(count for _, count in histories),
        "batches": [
            [
                {"history_id": identity, "session_count": count}
                for identity, count in batch
            ]
            for batch in batched(histories, batch_size, strict=False)
        ],
    }


def main() -> None:
    """Write a new owner-only plan for a full integrity scan."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="New file for the cohort plan."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=_ROOT / "benchmarks/manifests/dev-halumem-integrity.json",
    )
    parser.add_argument(
        "--dataset", type=Path, help="Path to the pinned dataset file."
    )
    parser.add_argument(
        "--batch-size", type=int, default=2, help="Whole histories per batch."
    )
    args = parser.parse_args()
    try:
        manifest = load_manifest(args.manifest)
        dataset = args.dataset or _ROOT / "benchmarks/data" / manifest.file
        cohort = plan(manifest, dataset, args.batch_size)
        save_private(args.output, cohort)
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))
    print(
        f"Planned {cohort['history_count']} histories and {cohort['session_count']} sessions."
    )


if __name__ == "__main__":
    main()
