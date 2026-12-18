"""Freeze one pinned HaluMem task-behavior reference before execution."""

import argparse
import json
from pathlib import Path

from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import record, text
from benchmarks.inputs.prepared import read_workload
from benchmarks.loaders import halumem
from benchmarks.preparation.manifest import Manifest, load_manifest
from benchmarks.preparation.selection import verified_dataset


def memory_reference(
    workload: Path, provenance: Path, selector: str, expectation: object
) -> dict[str, object]:
    """Freeze an operator's memory obligation and its source turn.

    The operator authorizes the concrete fact and attests why the selected
    decision must get it from memory. A published task or answer supplies
    neither authority. Verify that the cited original user message belongs
    to the actual prepared history before handing the input to Core.
    """
    document = record(expectation)
    if document.keys() != {"fact", "source_locator", "basis"}:
        raise ValueError("Provide fact, source_locator and basis")
    fact = text(document["fact"])
    locator = text(document["source_locator"])
    basis = text(document["basis"])
    history, task = read_workload(workload)
    sessions = record(
        record(json.loads(provenance.read_text(encoding="utf-8")))["sessions"]
    )
    original_turns: set[str] = set()
    for session in history.sessions:
        sources = record(record(sessions[session.session_id])["messages"])
        original_turns.update(
            text(record(sources[message.message_id])["source_locator"])
            for message in session.messages
            if message.original_role == "user"
        )
    if (
        not fact.strip()
        or not basis.strip()
        or len(basis.encode()) > 1024
        or locator not in original_turns
    ):
        raise ValueError(
            "The memory obligation needs a basis and a cited original user turn"
        )
    return {
        "texts": [fact],
        "source": {
            "kind": "Benchmark",
            "dataset_revision": history.dataset.revision,
            "file_digest": history.dataset.digest,
            "sample_locator": selector,
            "annotation_locator": locator,
            "cutoff": {
                "session_count": task.session_count,
                "original_time": task.original_time,
            },
            "conversion_version": "memory-context-1",
        },
        "placement": {"kind": "Planned", "slot": selector},
        "approval_basis": basis,
    }


def task_reference(
    manifest: Manifest, dataset: Path, selector: str
) -> dict[str, object]:
    """Convert the official task and answer without treating its evidence as obligatory recall."""
    if manifest.format != "halumem" or selector not in manifest.task_ids:
        raise ValueError("Choose a HaluMem task from the pinned manifest")
    original = halumem.parse_selector(selector)
    history_id, session, question = original
    with verified_dataset(manifest, dataset) as source:
        row = halumem.read_rows(source, {history_id})[history_id]
    _, task, labels = halumem.load_case(
        manifest.dataset,
        row,
        original,
        manifest.max_sessions,
        export_labels=True,
    )
    if labels is None:
        raise ValueError("The original task lacks an independent reference")
    answer = text(labels["reference_answer"])
    if not answer.strip():
        raise ValueError("The original task lacks a usable answer")
    return {
        "texts": [
            f"Task requirement: {task.question}",
            f"Reference answer: {answer}",
        ],
        "source": {
            "kind": "Benchmark",
            "dataset_revision": manifest.dataset.revision,
            "file_digest": manifest.dataset.digest,
            "sample_locator": selector,
            "annotation_locator": f"/sessions/{session}/questions/{question}/answer",
            "cutoff": {
                "session_count": task.session_count,
                "original_time": task.original_time,
            },
            "conversion_version": "halumem-task-behavior-1",
        },
        "placement": {"kind": "Planned", "slot": selector},
    }


def main() -> None:
    """Write the selected reference into a new private evaluator file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--task")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        manifest = load_manifest(args.manifest)
        selector = args.task
        if selector is None:
            if len(manifest.task_ids) != 1:
                raise ValueError("Select one pinned task with --task")
            selector = manifest.task_ids[0]
        reference = task_reference(manifest, args.dataset, selector)
        save_private(args.output, reference)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Independent reference preparation failed: {error}\n")


if __name__ == "__main__":
    main()
