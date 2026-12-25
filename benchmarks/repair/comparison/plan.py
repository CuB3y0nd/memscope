"""Bind the reviewed proposal to the exact captured native checkpoints."""

import json
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from memscope_runner.fields import items, record, text
from memscope_runner.workflow.planning import Plan

from benchmarks.inputs.prepared import read_prepared
from benchmarks.runner.mem0.comparison import Comparison
from benchmarks.runner.mem0.paired import PairedSnapshot
from benchmarks.runner.mem0.replacement import Replacement
from benchmarks.runner.restored.verification import qualified_task


def checkpoint(plan: dict[str, object], arm: str) -> PairedSnapshot:
    """Admit only the exact retained native artifact for the selected arm."""
    entry = record(record(plan["checkpoints"])[arm])
    directory = Path(text(entry["directory"]))
    if not directory.is_absolute():
        raise ValueError(
            "Expected an absolute directory for the verified checkpoint"
        )
    return PairedSnapshot(directory, text(entry["sha256"]))


def frozen_comparison(path: Path) -> tuple[dict[str, object], Comparison]:
    """Open the frozen edit and confirm its original sealed workload."""
    frozen_bytes = path.read_bytes()
    frozen = record(json.loads(frozen_bytes))
    edit = record(frozen["replacement"])
    comparison = Comparison(
        PairedSnapshot(
            Path(text(frozen["origin"])) / "native",
            text(record(frozen["inventory"])["baseline_sha256"]),
        ),
        Replacement(
            text(edit["native_id"]),
            text(edit["previous"]),
            text(edit["content"]),
        ),
        sha256(frozen_bytes).hexdigest(),
    )
    inventory = record(frozen["inventory"])
    if (
        comparison.baseline.verified_manifest()["workload"].history_sha256
        != inventory["workload_sha256"]
    ):
        raise ValueError("The comparison identifies a different workload")
    return frozen, comparison


def write_recovery_inputs(
    plan: dict[str, object],
) -> tuple[dict[str, dict[str, object]], Plan, dict[str, object] | None]:
    """Bind a reviewed write, its sealed stores, and an independently reviewed task pair."""
    workload = Path(text(plan["admitted_input"]))
    history, task = read_prepared(workload)
    workload_digest = sha256(workload.read_bytes()).hexdigest()
    if workload_digest != plan["workload_sha256"]:
        raise ValueError(
            "A write recovery requires the exact admitted workload"
        )
    frozen, comparison = frozen_comparison(Path(text(plan["comparison_file"])))
    approved = Plan(
        record(frozen["finding"]),
        text(frozen["source"]),
        record(frozen["proposal"]),
        record(frozen["review"]),
    )
    original = None
    if frozen.get("original_task") is not None:
        original = record(frozen["original_task"])
        frame = qualified_task(record(original["frame"]))
        if (
            (
                task is not None
                and (
                    frame.question != task.question
                    or frame.task_id != task.task_id
                )
            )
            or frame.history_id != history.history_id
            or frame.question != approved.proposal["affected_task"]
            or original["checkpoint_sha256"] != comparison.baseline.sha256
            or original["recall_policy"] != asdict(frame.recall)
        ):
            raise ValueError(
                "The frozen original task is unrelated to this recovery"
            )
    elif (
        task is not None and task.question == approved.proposal["affected_task"]
    ):
        raise ValueError("The original task lacks an authorized replay receipt")
    if approved.proposal[
        "replacement"
    ] != comparison.replacement.content or plan["records"] != len(
        record(record(frozen["inventory"])["records"])
    ):
        raise ValueError("The reviewed proposal or native inventory changed")
    if Path(text(frozen["workload"])) != workload:
        raise ValueError("The native replacement approved a different history")
    control = checkpoint(plan, "control")
    treatment = checkpoint(plan, "treatment")
    source = control.verified_manifest()
    changed = treatment.verified_manifest()
    receipt = record(
        json.loads(Path(text(plan["replacement_receipt"])).read_bytes())
    )
    events = Path(text(plan["replacement_journal"])).read_bytes()
    observations = items(record(json.loads(events))["events"])
    mutation_source = text(plan["replacement_source"])
    if (
        comparison.baseline != control
        or source["workload"].scope != history.history_id
        or source["workload"].history_sha256 != workload_digest
        or any(
            source[key] != changed[key]
            for key in ("workload", "runtime", "index")
        )
        or control.sha256 == treatment.sha256
        or receipt["plan_sha256"] != comparison.digest
        or receipt["previous_points_sha256"]
        != record(frozen["inventory"])["points_sha256"]
        or receipt["arm"] != "treatment"
        or receipt["changed_records"] != 1
        or receipt["baseline_sha256"] != control.sha256
        or receipt["treatment_sha256"] != treatment.sha256
        or receipt["journal_sha256"] != sha256(events).hexdigest()
        or receipt["mutation_event"]
        != comparison.mutation_reference(
            observations, "treatment", mutation_source
        )
        or receipt["previous_points_sha256"]
        == receipt["task_entry_points_sha256"]
    ):
        raise ValueError(
            "The recovery checkpoints do not prove a single approved native replacement"
        )
    return (
        {
            "control": {
                "records": plan["records"],
                "comparison": {
                    **receipt,
                    "arm": "control",
                    "task_entry_points_sha256": receipt[
                        "previous_points_sha256"
                    ],
                },
            },
            "treatment": {"records": plan["records"], "comparison": receipt},
        },
        approved,
        original,
    )
