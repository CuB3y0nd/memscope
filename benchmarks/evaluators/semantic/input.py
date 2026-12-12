"""Verify the independent HaluMem claim against the pinned original dataset."""

from dataclasses import asdict, dataclass
from pathlib import Path

from benchmarks.inputs.json_fields import items, record, text
from benchmarks.loaders import halumem
from benchmarks.preparation.manifest import Manifest
from benchmarks.preparation.selection import verified_dataset


@dataclass(frozen=True)
class ApprovedClaim:
    """Exact source proposition and reviewed path in a pinned benchmark study."""

    text: str
    source_task: str
    source_pointer: str


def load_claim(
    manifest: Manifest,
    dataset: Path,
    workload: dict[str, object],
    claim_index: int,
) -> ApprovedClaim:
    """Read one operator-selected claim from the authorized original input.

    Verify dataset, split, original task, history and session prefix against
    trusted workload provenance. Input IDs never identify native memories.
    """
    source_task = text(workload["source_task_id"])
    if (
        manifest.format != "halumem"
        or manifest.split != "development"
        or workload["split"] != manifest.split
        or workload["dataset"] != asdict(manifest.dataset)
        or source_task not in manifest.task_ids
    ):
        raise ValueError(
            "The replay does not match the pinned HaluMem development study"
        )
    selector = halumem.parse_selector(source_task)
    history_id, session, question = selector
    with verified_dataset(manifest, dataset) as source:
        row = halumem.read_rows(source, {history_id})[history_id]
    history, task, labels = halumem.load_case(
        manifest.dataset,
        row,
        selector,
        manifest.max_sessions,
        export_labels=True,
    )
    sessions = record(workload["sessions"])
    source_sessions = {
        (
            text(record(item)["session_id"]),
            record(item)["original_time"],
            record(item)["original_end_time"],
        )
        for item in sessions.values()
    }
    expected_sessions = {
        (item.session_id, item.original_time, item.original_end_time)
        for item in history.sessions
    }
    if (
        workload["source_history_id"] != history.history_id
        or workload["session_count"] != task.session_count
        or len(sessions) != task.session_count
        or source_sessions != expected_sessions
    ):
        raise ValueError(
            "The replay history or source cutoff differs from the study"
        )
    if labels is None:
        raise ValueError("No independent HaluMem labels were loaded")
    answers = items(labels["answer_evidence"])
    if not 0 <= claim_index < len(answers):
        raise ValueError(
            "Approved claim is outside the independent evidence labels"
        )
    claim = text(record(answers[claim_index])["memory_content"])
    if not claim.strip():
        raise ValueError("The approved claim is empty")
    return ApprovedClaim(
        claim,
        source_task,
        f"/sessions/{session}/questions/{question}/evidence/{claim_index}/memory_content",
    )
