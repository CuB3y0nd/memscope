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


def _freeze(plan: Plan, intake: Path) -> Row:
    """Resolve identity by the exact observation. Never rediscover it by text."""
    origin = intake / "origin"
    inventory = read(origin / "inventory.json")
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
    if (
        record(inventory["records"]).get(native_id) != previous
        or previous == replacement
    ):
        raise Stopped(
            "The proposed edit no longer matches the native readback."
        )
    _, task = read_prepared(intake / "input.json")
    original = None
    if task is not None and task.question == plan.proposal["affected_task"]:
        retained = origin / "original-task.json"
        if not retained.is_file():
            raise Stopped(
                "The original task lacks a verified entry and model request."
            )
        original = read(retained)
        if original["checkpoint_sha256"] != inventory[
            "baseline_sha256"
        ] or not any(
            item == {"native_id": native_id, "text": previous}
            for item in items(original["records"])
        ):
            raise Stopped(
                "The original task did not submit the reviewed memory from this baseline."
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
    root: Path, journal: AttemptJournal, port: int, intake: Path, plan: Plan
) -> None:
    """Bind the treatment receipt to both reviewed tasks before either can run."""
    candidate = root / "comparison.json"
    frozen = _freeze(plan, intake)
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
                    "directory": str(intake / "origin/native"),
                    "sha256": inventory["baseline_sha256"],
                },
                "treatment": {
                    "directory": str(changed / "native"),
                    "sha256": receipt["treatment_sha256"],
                },
            },
        },
    )
