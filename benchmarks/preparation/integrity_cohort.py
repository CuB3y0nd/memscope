"""Freeze pinned HaluMem input for a source-integrity replay."""

import argparse
import hashlib
import os
from dataclasses import asdict
from itertools import batched
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import items
from benchmarks.loaders.halumem import history_rows, load_history
from benchmarks.preparation.export import export_case
from benchmarks.preparation.manifest import Manifest, load_manifest
from benchmarks.preparation.selection import verified_dataset

_ROOT = Path(__file__).resolve().parents[2]


def plan(
    manifest: Manifest,
    dataset: Path,
    batch_size: int,
    *,
    destination: Path | None = None,
    history_position: int | None = None,
    sessions: int | None = None,
) -> dict[str, object]:
    """Partition complete histories or freeze one exact development prefix.

    The manifest binds the source file. Its QA selectors and prefix limit
    apply to individual task replays. The integrity scan never exports answer
    text, annotations, or dialogue in the cohort plan.

    Omit both prefix options to plan the entire file. Supply both for a
    development manifest, with a one-based history position and the exact
    number of sessions to ingest. Unknown positions, unavailable cutoffs,
    and ambiguous identities raise ValueError. If destination is provided,
    write prepared, label-free workloads under that directory.
    """
    if manifest.format != "halumem" or batch_size < 1:
        raise ValueError(
            "Choose a pinned HaluMem source and a positive batch size"
        )
    if (
        (history_position is None) != (sessions is None)
        or (history_position is not None and history_position < 1)
        or (sessions is not None and sessions < 1)
    ):
        raise ValueError(
            "A prefix needs a positive history position and session cutoff"
        )
    if history_position is not None and manifest.split != "development":
        raise ValueError("Choose a development manifest for a fixed prefix")
    batches: list[list[dict[str, object]]] = []
    session_count = 0
    with verified_dataset(manifest, dataset) as source:
        selected = history_rows(source)
        if history_position is not None:
            selected = (
                history
                for position, history in enumerate(selected, 1)
                if position == history_position
            )
        for index, rows in enumerate(
            batched(selected, batch_size, strict=False), 1
        ):
            output = (
                destination / f"batch-{index:03d}"
                if destination is not None
                else None
            )
            if output is not None:
                output.mkdir(mode=0o700)
            batch: list[dict[str, object]] = []
            for identity, row in rows:
                history = (
                    load_history(manifest.dataset, identity, row, sessions)
                    if sessions is not None or output is not None
                    else None
                )
                count = (
                    len(history.sessions)
                    if history is not None
                    else len(items(row["sessions"]))
                )
                session_count += count
                entry: dict[str, object] = {
                    "history_id": identity,
                    "session_count": count,
                }
                if (
                    output is not None
                    and destination is not None
                    and history is not None
                ):
                    prepared = export_case(
                        output, manifest, history, None, None
                    )
                    entry["workload"] = str(
                        prepared.input.parent.relative_to(destination)
                    )
                    with prepared.input.open("rb") as source_input:
                        entry["input_sha256"] = hashlib.file_digest(
                            source_input, "sha256"
                        ).hexdigest()
                batch.append(entry)
            batches.append(batch)
    if not batches:
        if history_position is not None:
            raise ValueError("History position outside the pinned dataset")
        raise ValueError("No HaluMem histories are available to scan")
    return {
        "dataset": asdict(manifest.dataset),
        "history_count": sum(map(len, batches)),
        "session_count": session_count,
        "batches": batches,
    }


def main() -> None:
    """Write a new owner-only plan for an integrity scan."""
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
    parser.add_argument(
        "--prepare-dir",
        type=Path,
        help="New directory for ingestion-only workloads.",
    )
    parser.add_argument(
        "--history-position",
        type=int,
        help="One-based history in the pinned file.",
    )
    parser.add_argument(
        "--sessions",
        type=int,
        help="Number of consecutive sessions from its start.",
    )
    args = parser.parse_args()
    try:
        manifest = load_manifest(args.manifest)
        dataset = args.dataset or _ROOT / "benchmarks/data" / manifest.file
        if args.prepare_dir is None:
            cohort = plan(
                manifest,
                dataset,
                args.batch_size,
                history_position=args.history_position,
                sessions=args.sessions,
            )
            save_private(args.output, cohort)
        else:
            if args.prepare_dir.exists() or args.output.exists():
                raise FileExistsError("Choose fresh plan and workload paths")
            with TemporaryDirectory(dir=args.prepare_dir.parent) as temporary:
                staging = Path(temporary) / "workloads"
                staging.mkdir(mode=0o700)
                cohort = plan(
                    manifest,
                    dataset,
                    args.batch_size,
                    destination=staging,
                    history_position=args.history_position,
                    sessions=args.sessions,
                )
                os.rename(staging, args.prepare_dir)
            save_private(args.output, cohort)
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))
    print(
        f"Planned {cohort['history_count']} histories and {cohort['session_count']} sessions."
    )


if __name__ == "__main__":
    main()
