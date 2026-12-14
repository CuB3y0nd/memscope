"""Verify that the selected task and comparison match the published workload."""

import json
from hashlib import sha256
from pathlib import Path

import pytest

from suite.snapshots.experiment_plan import BehaviorGoal, verify_task


def test_requires_same_published_history_and_cutoff(tmp_path: Path) -> None:
    """A plausible question is insufficient without its original source boundary."""
    dataset = tmp_path / "dataset.jsonl"
    dataset.write_text(
        json.dumps(
            {
                "uuid": "publisher-history",
                "sessions": [
                    {
                        "questions": [
                            {
                                "question": "Which activity?",
                                "answer": "Walking.",
                            },
                            {
                                "question": "What is their employment status?",
                                "answer": "Retired.",
                            },
                        ]
                    }
                ],
            }
        )
        + "\n"
    )
    raw_digest = sha256(dataset.read_bytes()).hexdigest()
    workload = tmp_path / "input.json"
    workload.write_text(
        json.dumps(
            {
                "task": {
                    "question": "What is their employment status?",
                    "session_count": 1,
                },
            }
        )
    )
    (tmp_path / "provenance.json").write_text(
        json.dumps(
            {
                "source_history_id": "publisher-history",
                "source_task_id": "publisher-history#0#1",
                "session_count": 1,
                "dataset": {"digest": raw_digest},
            }
        )
    )
    plan: dict[str, object] = {
        "behavior_goal": "preservation",
        "admitted_input": str(workload),
        "dataset_file": str(dataset),
        "dataset_sha256": raw_digest,
        "workload_sha256": sha256(workload.read_bytes()).hexdigest(),
        "source_task": "publisher-history#0#0",
        "question": "Which activity?",
        "reference": ["Task requirement: Which activity?", "Walking."],
    }
    assert verify_task(plan) is BehaviorGoal.PRESERVATION
    with pytest.raises(ValueError, match="history or cutoff"):
        verify_task({**plan, "source_task": "publisher-history#1#0"})
    with pytest.raises(ValueError, match="published question"):
        verify_task({**plan, "question": "A new question?"})
    with pytest.raises(ValueError, match="requires the original task"):
        verify_task({**plan, "behavior_goal": "recovery"})
    assert (
        verify_task(
            {
                **plan,
                "behavior_goal": "recovery",
                "source_task": "publisher-history#0#1",
                "question": "What is their employment status?",
                "reference": [
                    "Task requirement: What is their employment status?",
                    "Retired.",
                ],
            }
        )
        is BehaviorGoal.RECOVERY
    )
