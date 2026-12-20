"""Seal one Analyst-proposed edit and the independently approved task pair."""

import json
from pathlib import Path

from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import record
from benchmarks.repair.prepare import prepare
from benchmarks.runner.journal import AttemptJournal


def _read(path: Path) -> dict[str, object]:
    return record(json.loads(path.read_bytes()))


def prepare_treatment(
    root: Path, journal: AttemptJournal, port: int, scenario: Path
) -> None:
    """Seal the verified one-edit copy and link both task checks to the note."""
    case = _read(root / "case.json")
    if case != _read(scenario):
        raise ValueError("The preregistered control changed")
    finding = _read(root / "finding.json")
    candidate = root / "comparison.json"
    frozen = _read(candidate)
    inventory = record(frozen["inventory"])
    changed = root / "edited"
    prepare("treatment", candidate, changed, journal, port)
    receipt = _read(changed / "prepared.json")
    save_private(
        root / "plan.json",
        {
            "origin_finding": {
                "id": finding["id"],
                "revision": finding["revision"],
                "reference_source": {
                    "kind": "Excerpt",
                    "origin": case["origin"],
                    "excerpt": case["source"],
                },
                "recovery_task_text": "/question",
            },
            "behavior_goal": "recovery",
            "admitted_input": frozen["workload"],
            "workload_sha256": inventory["workload_sha256"],
            "records": len(record(inventory["records"])),
            "comparison_file": str(candidate),
            "replacement_receipt": str(changed / "prepared.json"),
            "replacement_journal": str(changed / "journal.json"),
            "replacement_source": journal.capture["backend"]["id"],
            "state_reference_file": str(root / "state-reference.json"),
            "checkpoints": {
                "control": {
                    "directory": str(Path(str(frozen["origin"])) / "native"),
                    "sha256": inventory["baseline_sha256"],
                },
                "treatment": {
                    "directory": str(changed / "native"),
                    "sha256": receipt["treatment_sha256"],
                },
            },
            "question": case["question"],
            "reference": [case["question"], case["expectation"]],
            "regression": {
                "question": case["normal_question"],
                "reference": [
                    case["normal_question"],
                    case["normal_expectation"],
                ],
            },
        },
    )
