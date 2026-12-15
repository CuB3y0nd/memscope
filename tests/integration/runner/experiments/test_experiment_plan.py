"""Verify that the selected task and comparison match the published workload."""

import json
from hashlib import sha256
from pathlib import Path

import pytest

from runner.experiments.experiment_plan import BehaviorGoal, verify_task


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
                "history": {"dataset": {"digest": raw_digest}},
                "task": {
                    "task_id": "prepared-task",
                    "question": "What is their employment status?",
                    "session_count": 1,
                },
            }
        )
    )
    provenance = tmp_path / "provenance.json"
    provenance.write_text(
        json.dumps(
            {
                "source_history_id": "publisher-history",
                "task_id": "prepared-task",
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
        "provenance_sha256": sha256(provenance.read_bytes()).hexdigest(),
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
    recovery = {
        **plan,
        "behavior_goal": "recovery",
        "source_task": "publisher-history#0#1",
        "question": "What is their employment status?",
        "reference": [
            "Task requirement: What is their employment status?",
            "Retired.",
        ],
    }
    with pytest.raises(ValueError, match="requires a frozen normal task"):
        verify_task(recovery)
    recovery["regression"] = {
        "source_task": plan["source_task"],
        "question": plan["question"],
        "reference": plan["reference"],
    }
    assert verify_task(recovery) is BehaviorGoal.RECOVERY
    with pytest.raises(ValueError, match="same approved cutoff"):
        verify_task(
            {
                **recovery,
                "regression": {
                    "source_task": "publisher-history#1#0",
                    "question": plan["question"],
                    "reference": plan["reference"],
                },
            }
        )
    original_provenance = provenance.read_text()
    provenance.write_text(
        original_provenance.replace("prepared-task", "another-task")
    )
    with pytest.raises(ValueError, match="approved task provenance"):
        verify_task(recovery)
    with pytest.raises(ValueError, match="history or cutoff"):
        verify_task(
            {
                **recovery,
                "provenance_sha256": sha256(
                    provenance.read_bytes()
                ).hexdigest(),
            }
        )

    published = dataset.read_text()
    dataset.write_text(published.replace("Retired.", "Working."))
    substituted = sha256(dataset.read_bytes()).hexdigest()
    provenance.write_text(original_provenance.replace(raw_digest, substituted))
    with pytest.raises(ValueError, match="approved dataset"):
        verify_task(
            {
                **recovery,
                "dataset_sha256": substituted,
                "provenance_sha256": sha256(
                    provenance.read_bytes()
                ).hexdigest(),
                "reference": [
                    "Task requirement: What is their employment status?",
                    "Working.",
                ],
            }
        )

    row = json.loads(published)
    questions = row["sessions"][0]["questions"]
    questions.append({**questions[1], "answer": "Working."})
    dataset.write_text(json.dumps(row) + "\n")
    ambiguous = sha256(dataset.read_bytes()).hexdigest()
    provenance.write_text(original_provenance.replace(raw_digest, ambiguous))
    workload.write_text(workload.read_text().replace(raw_digest, ambiguous))
    with pytest.raises(ValueError, match="ambiguous at the approved cutoff"):
        verify_task(
            {
                **recovery,
                "dataset_sha256": ambiguous,
                "provenance_sha256": sha256(
                    provenance.read_bytes()
                ).hexdigest(),
                "workload_sha256": sha256(workload.read_bytes()).hexdigest(),
            }
        )
