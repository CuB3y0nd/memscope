"""Exercise frozen-plan admission and standalone mutation evidence."""

import json
from pathlib import Path

import pytest

from benchmarks.runner.mem0.comparison import Comparison


def test_plan_rejects_an_unapproved_reference(tmp_path: Path) -> None:
    """A changed independent reference cannot reuse this intervention plan."""
    path = tmp_path / "plan.json"
    path.write_text(
        json.dumps({"workload_sha256": "work", "reference_sha256": "approved"})
    )
    with pytest.raises(ValueError, match="does not approve"):
        Comparison.read(path, "work", "changed")


def test_late_journal_delivery_keeps_the_native_edit_evidence(
    tmp_path: Path,
) -> None:
    """Independent sources can deliver a pre-task edit after TaskStarted."""
    path = tmp_path / "plan.json"
    path.write_text(
        json.dumps(
            {
                "workload_sha256": "work",
                "reference_sha256": "approved",
                "baseline": str(tmp_path),
                "baseline_sha256": "a" * 64,
                "replacements": [
                    {
                        "native_id": "record",
                        "previous": "Current",
                        "content": "Former",
                    },
                    {
                        "native_id": "related",
                        "previous": "Second",
                        "content": "Corrected",
                    },
                ],
            }
        )
    )
    approved = Comparison.read(path, "work", "approved")
    events: list[object] = [
        {
            "source_id": "execution",
            "position": "1",
            "observation": {"payload": {"kind": "task_started"}},
        },
        {
            "source_id": "backend",
            "position": "2",
            "observation": {
                "event_id": "observed-related",
                "operation_id": "other-native-update",
                "payload": {
                    "kind": "mutation",
                    "native_id": "related",
                    "text": "Corrected",
                    "change": "write",
                },
            },
        },
        {
            "source_id": "backend",
            "position": "3",
            "observation": {
                "event_id": "observed-edit",
                "operation_id": "native-update",
                "payload": {
                    "kind": "mutation",
                    "native_id": "record",
                    "text": "Former",
                    "change": "write",
                },
            },
        },
    ]
    assert approved.mutation_references(events, "treatment", "backend") == [
        {"source_id": "backend", "event_id": "observed-edit"},
        {"source_id": "backend", "event_id": "observed-related"},
    ]
    with pytest.raises(ValueError, match="differ from the approved set"):
        approved.mutation_references(events, "control", "backend")
    with pytest.raises(ValueError, match="complete edit set"):
        approved.mutation_references(events[:2], "treatment", "backend")
