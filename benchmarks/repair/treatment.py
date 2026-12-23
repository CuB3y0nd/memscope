"""Bind the approved proposal to one observed native write and one cold baseline."""

import json
from hashlib import sha256
from pathlib import Path

from memscope_runner.fields import items, record, text
from memscope_runner.worker import read, save_private
from memscope_runner.workflow import Row, Stopped
from memscope_runner.workflow.planning import Plan

from benchmarks.inputs.prepared import read_prepared
from benchmarks.repair.prepare import prepare
from benchmarks.runner.journal import AttemptJournal


def freeze(plan: Plan, intake: Path) -> Row:
    """Resolve identity by the exact observation. Never rediscover it by text."""
    origin = intake / "origin"
    subject = record(plan.finding["subject"])
    raw = (origin / "journal.json").read_bytes()
    events = items(record(json.loads(raw))["events"])
    (write,) = (
        record(row["observation"])
        for row in map(record, events)
        if row["source_id"] == subject["source_id"]
        and record(row["observation"])["event_id"] == subject["event_id"]
    )
    mutation = record(write["payload"])
    if mutation.get("kind") != "mutation" or mutation.get("change") != "write":
        raise Stopped("This proposal does not identify a committed write.")
    native_id = text(mutation["native_id"])
    previous = text(mutation["text"])
    replacement = text(plan.proposal["replacement"])
    _, task = read_prepared(intake / "input.json")
    receipts = [
        (path.parent, read(path))
        for path in (
            origin / "original-task.json",
            *(origin / "tasks").glob("*/original-task.json"),
        )
        if path.is_file()
    ]
    if plan.task_result is not None:
        result = next(
            (
                observation
                for row in map(record, events)
                if row["source_id"] == plan.task_result["source_id"]
                and (observation := record(row["observation"]))["event_id"]
                == plan.task_result["event_id"]
                and record(observation["payload"]).get("kind") == "task_result"
            ),
            None,
        )
        if result is None:
            raise Stopped("The selected reply is outside this recording.")
        receipts = [
            (directory, receipt)
            for directory, receipt in receipts
            if receipt["run_id"] == result["run_id"]
            and record(receipt["start"])["source_id"]
            == plan.task_result["source_id"]
        ]
        if len(receipts) != 1:
            raise Stopped("The selected reply lacks an exact replay receipt.")
    matching_question = [
        (directory, receipt)
        for directory, receipt in receipts
        if record(receipt["frame"])["question"]
        == plan.proposal["affected_task"]
    ]
    matching_use = [
        (directory, receipt)
        for directory, receipt in matching_question
        if {"native_id": native_id, "text": previous}
        in items(receipt["records"])
    ]
    if len(matching_use) > 1:
        raise Stopped(
            "Several original tasks match. Select the exact observed run."
        )
    original = None
    if matching_use:
        ((origin, original),) = matching_use
    elif plan.task_result is not None:
        raise Stopped(
            "The proposed task does not replay the selected reply exactly."
        )
    elif matching_question or (
        task is not None and task.question == plan.proposal["affected_task"]
    ):
        raise Stopped(
            "The original task lacks verified use of the reviewed memory."
        )
    inventory = read(origin / "inventory.json")
    if (
        record(inventory["records"]).get(native_id) != previous
        or previous == replacement
        or (
            original is not None
            and original["checkpoint_sha256"] != inventory["baseline_sha256"]
        )
    ):
        raise Stopped(
            "The proposed edit no longer matches the native readback."
        )
    return {
        "origin": str(origin),
        "workload": str(intake / "input.json"),
        "inventory": inventory,
        "replacement": {
            "native_id": native_id,
            "previous": previous,
            "content": replacement,
        },
        "journal_sha256": sha256(raw).hexdigest(),
        "finding": {
            key: plan.finding[key] for key in ("id", "revision", "subject")
        },
        "source": plan.source,
        "proposal": plan.proposal,
        "review": plan.review,
        "original_task": original,
    }


def prepare_treatment(
    root: Path, journal: AttemptJournal, port: int, frozen: Row
) -> None:
    """Bind the treatment receipt to both reviewed tasks before either can run."""
    candidate = root / "comparison.json"
    save_private(candidate, frozen)
    inventory = record(frozen["inventory"])
    changed = root / "edited"
    prepare("treatment", candidate, changed, journal, port)
    receipt = read(changed / "prepared.json")
    save_private(
        root / "plan.json",
        {
            "admitted_input": frozen["workload"],
            "workload_sha256": inventory["workload_sha256"],
            "records": len(record(inventory["records"])),
            "comparison_file": str(candidate),
            "replacement_receipt": str(changed / "prepared.json"),
            "replacement_journal": str(changed / "journal.json"),
            "replacement_source": journal.capture["backend"]["id"],
            "checkpoints": {
                "control": {
                    "directory": str(Path(text(frozen["origin"])) / "native"),
                    "sha256": inventory["baseline_sha256"],
                },
                "treatment": {
                    "directory": str(changed / "native"),
                    "sha256": receipt["treatment_sha256"],
                },
            },
        },
    )
