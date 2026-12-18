"""Reject a reference from a different source task before starting a replay."""

import json
from pathlib import Path

import pytest

from benchmarks.application import requests
from benchmarks.evaluators.behavior.planned_task import freeze
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.schema import (
    DatasetRef,
    History,
    Message,
    Session,
    TaskInput,
)
from benchmarks.preparation.export import export_case
from benchmarks.preparation.manifest import Manifest


@pytest.mark.parametrize("mismatch", ["sample", "cutoff", "question"])
def test_refuses_mixed_reference_before_approval(
    tmp_path: Path, mismatch: str
) -> None:
    """The same text or namespace cannot establish applicability for the wrong task."""
    dataset = DatasetRef("fixture", "revision", "variant", "a" * 64)
    original = TaskInput(
        "original-task", "history", "Where is the station?", None, 1
    )
    session = Session(
        "session",
        None,
        (Message("turn", "user", None, "The station is downtown.", "turn"),),
    )
    manifest = Manifest(
        dataset,
        "halumem",
        "fixture.jsonl",
        10,
        "development",
        (original.task_id,),
        1,
        60,
    )
    prepared = export_case(
        tmp_path,
        manifest,
        History(dataset, "history", (session,)),
        original,
        None,
    )
    capture = tmp_path / "capture.json"
    notes = tmp_path / "reference.json"
    request_file = tmp_path / "requests.jsonl"
    plan = tmp_path / "plan.json"
    save_private(capture, {"execution": {"id": "fixture-execution"}})
    save_private(
        notes,
        {
            "texts": [
                f"Task requirement: {original.question}",
                "Reference answer: Downtown.",
            ],
            "source": {
                "kind": "Benchmark",
                "sample_locator": "another-task"
                if mismatch == "sample"
                else original.task_id,
                "dataset_revision": dataset.revision,
                "file_digest": dataset.digest,
                "cutoff": {
                    "session_count": 2 if mismatch == "cutoff" else 1,
                    "original_time": None,
                },
            },
            "placement": {"kind": "Planned", "slot": original.task_id},
        },
    )
    with request_file.open("x", encoding="utf-8") as stream:
        for frame in requests(prepared.input):
            if frame["operation"] == "task" and mismatch == "question":
                frame["question"] = "Where is the library?"
            stream.write(json.dumps(frame) + "\n")
    with pytest.raises(ValueError, match="do not match"):
        freeze(
            tmp_path / "unused-cli",
            capture,
            notes,
            prepared.provenance,
            prepared.input,
            request_file,
            plan,
        )
    assert not plan.exists()
