"""Admit the exact published task and the reviewed native checkpoints."""

import json
from enum import StrEnum
from hashlib import file_digest, sha256
from pathlib import Path

from backends.mem0.suite.snapshots.paired import PairedSnapshot
from backends.mem0.suite.snapshots.replacement import Replacement
from cases.queries.comparison import Comparison

from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.prepared import read_prepared
from benchmarks.loaders.halumem import parse_selector, read_rows


class BehaviorGoal(StrEnum):
    """Independent expectations fixed for the selected task before dispatch."""

    PRESERVATION = "preservation"
    RECOVERY = "recovery"


def verify_task(plan: dict[str, object]) -> BehaviorGoal:
    """Match the original HaluMem task and cutoff to the admitted native workload."""
    goal = BehaviorGoal(text(plan["behavior_goal"]))
    admitted = Path(text(plan["admitted_input"]))
    source = Path(text(plan["dataset_file"]))
    if not admitted.is_absolute() or not source.is_absolute():
        raise ValueError(
            "Expected exact absolute admitted input and dataset paths"
        )
    prepared = admitted.read_bytes()
    if sha256(prepared).hexdigest() != plan["workload_sha256"]:
        raise ValueError(
            "The task does not identify the approved original workload"
        )
    workload = record(json.loads(prepared))
    original = record(workload["task"])
    dataset = record(record(workload["history"])["dataset"])
    digest = text(dataset["digest"])
    source_mapping = admitted.with_name("provenance.json").read_bytes()
    if sha256(source_mapping).hexdigest() != plan["provenance_sha256"]:
        raise ValueError(
            "The source mapping differs from the approved task provenance"
        )
    provenance = record(json.loads(source_mapping))
    if plan["dataset_sha256"] != digest or provenance["dataset"] != dataset:
        raise ValueError("The source differs from the approved dataset")
    selector = text(plan["source_task"])
    history_id, session, question = parse_selector(selector)
    if (
        provenance["task_id"] != original["task_id"]
        or history_id != provenance["source_history_id"]
        or session + 1 != provenance["session_count"]
        or session + 1 != original["session_count"]
    ):
        raise ValueError(
            "The selected task changes the original history or cutoff"
        )
    with source.open("rb") as data:
        if file_digest(data, "sha256").hexdigest() != digest:
            raise ValueError(
                "The published dataset differs from the admitted revision"
            )
        data.seek(0)
        row = read_rows(data, {history_id})[history_id]
    session_row = record(items(row["sessions"])[session])
    questions = list(map(record, items(session_row["questions"])))
    task = questions[question]
    if task["question"] != plan["question"] or plan["reference"] != [
        f"Task requirement: {task['question']}",
        task["answer"],
    ]:
        raise ValueError(
            "The task and reference differ from the published question"
        )
    if goal is BehaviorGoal.RECOVERY:
        if (
            selector != provenance["source_task_id"]
            or task["question"] != original["question"]
        ):
            raise ValueError(
                "Behavior recovery requires the original task and cutoff"
            )
        if (
            sum(item["question"] == original["question"] for item in questions)
            != 1
        ):
            raise ValueError(
                "The original question is ambiguous at the approved cutoff"
            )
        if "regression" not in plan:
            raise ValueError("Recovery requires a frozen normal task")
        normal = record(plan["regression"])
        normal_history, normal_session, normal_index = parse_selector(
            text(normal["source_task"])
        )
        if (
            normal_history != history_id
            or normal_session != session
            or normal_index == question
            or not 0 <= normal_index < len(questions)
        ):
            raise ValueError(
                "The normal task must use the same approved cutoff"
            )
        expected = questions[normal_index]
        if (
            normal["question"] != expected["question"]
            or normal["question"] == plan["question"]
            or normal["reference"]
            != [
                f"Task requirement: {expected['question']}",
                expected["answer"],
            ]
        ):
            raise ValueError(
                "The normal task and reference differ from the published question"
            )
    elif plan.get("regression") is not None:
        raise ValueError(
            "The preservation plan already evaluates its normal task"
        )
    return goal


def checkpoint(plan: dict[str, object], arm: str) -> PairedSnapshot:
    """Admit only the exact retained native artifact for the selected arm."""
    entry = record(record(plan["checkpoints"])[arm])
    directory = Path(text(entry["directory"]))
    if not directory.is_absolute():
        raise ValueError(
            "Expected an absolute directory for the verified checkpoint"
        )
    return PairedSnapshot(directory, text(entry["sha256"]))


def verify_checkpoints(plan: dict[str, object]) -> dict[str, dict[str, object]]:
    """Bind each retained arm to its prior state review and one matched comparison."""
    reports = {}
    comparison = []
    manifests = []
    for arm, expected in (("control", "violated"), ("treatment", "satisfied")):
        artifact = checkpoint(plan, arm)
        entry = record(record(plan["checkpoints"])[arm])
        report = (artifact.directory.parent / "state-check.json").read_bytes()
        review = (artifact.directory.parent / "review.json").read_bytes()
        if (
            sha256(report).hexdigest() != entry["state_check_sha256"]
            or sha256(review).hexdigest() != entry["review_sha256"]
        ):
            raise ValueError(
                "The prior comparison records differ from the approved plan"
            )
        observed, reviewed = (
            record(json.loads(data)) for data in (report, review)
        )
        evidence = record(observed["comparison"])
        if (
            observed["task_entry_artifact_sha256"] != artifact.sha256
            or observed["workload_sha256"] != plan["workload_sha256"]
            or observed["records"] != plan["records"]
            or evidence["arm"] != arm
            or record(reviewed["result"])["outcome"] != expected
            or record(reviewed["verification"])["request_sha256"]
            != record(observed["pending"])["request_sha256"]
        ):
            raise ValueError(
                "The checkpoint is not bound to its verified original arm"
            )
        reports[arm] = observed
        comparison.append(evidence)
        manifests.append(artifact.verified_manifest())
    before, after = manifests
    original = before["workload"]
    if (
        original != after["workload"]
        or original.embedding_source != "llama.cpp"
        or before["runtime"] != after["runtime"]
        or before["index"] != after["index"]
        or any(
            comparison[0][key] != comparison[1][key]
            for key in (
                "plan_sha256",
                "baseline_sha256",
                "previous_points_sha256",
            )
        )
    ):
        raise ValueError(
            "The approved checkpoints do not share one live native baseline"
        )

    return reports


def state_reference(
    plan: dict[str, object], reports: dict[str, dict[str, object]]
) -> list[str]:
    """Bind the independently reviewed state input to both prior approvals."""
    path = Path(text(plan["state_reference_file"]))
    if not path.is_absolute():
        raise ValueError("Expected an absolute independent state reference")
    content = path.read_bytes()
    digest = sha256(content).hexdigest()
    reference = list(map(text, items(json.loads(content))))
    if not reference or not all(value.strip() for value in reference):
        raise ValueError("The state reference is missing independent text")
    if any(report["reference_sha256"] != digest for report in reports.values()):
        raise ValueError(
            "The state reference differs from the approved native comparison"
        )
    return reference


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
) -> tuple[dict[str, dict[str, object]], list[str]]:
    """Bind a reviewed write, its sealed stores, and an owner-selected task pair."""
    workload = Path(text(plan["admitted_input"]))
    history, task = read_prepared(workload)
    workload_digest = sha256(workload.read_bytes()).hexdigest()
    if task is not None or workload_digest != plan["workload_sha256"]:
        raise ValueError(
            "A write recovery requires the admitted ingestion-only workload"
        )
    normal = record(plan["regression"])
    if text(plan["question"]).strip() == text(normal["question"]).strip():
        raise ValueError(
            "Reserve a distinct normal task with an independent expectation"
        )
    path = Path(text(plan["state_reference_file"]))
    content = path.read_bytes()
    reference = list(map(text, items(json.loads(content))))
    if not reference or not all(value.strip() for value in reference):
        raise ValueError("A reviewed state reference is required")
    frozen, comparison = frozen_comparison(Path(text(plan["comparison_file"])))
    tasks = record(record(frozen["draft"])["tasks"])
    review = record(record(frozen["review"])["review"])
    if (
        plan["question"] not in (tasks["original"], tasks.get("variant"))
        or normal["question"] != tasks["normal"]
        or any(
            review[criterion] is not True
            for criterion in ("neutral", "independent_control")
        )
        or ("variant" in tasks and review["equivalent"] is not True)
    ):
        raise ValueError(
            "The tasks must match the independently reviewed probes"
        )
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
    return {
        "control": {
            "records": plan["records"],
            "comparison": {
                **receipt,
                "arm": "control",
                "task_entry_points_sha256": receipt["previous_points_sha256"],
            },
        },
        "treatment": {"records": plan["records"], "comparison": receipt},
    }, reference
