"""Freeze and bind one private check around a real reference replay."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from benchmarks.application import last_frame
from benchmarks.evaluators.journal import check, save_private
from benchmarks.evaluators.review import persist_review
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.prepared import read_workload

_MAX_ARTIFACT_BYTES = 8 * 1024 * 1024


def _read(path: Path) -> dict[str, object]:
    """Read one private replay artifact within the development evidence limit."""
    with path.open("rb") as source:
        data = source.read(_MAX_ARTIFACT_BYTES + 1)
    if len(data) > _MAX_ARTIFACT_BYTES:
        raise ValueError("The replay artifact exceeds the task check limit")
    return record(json.loads(data))


def freeze(
    binary: Path,
    capture: Path,
    reference: Path,
    provenance: Path,
    workload: Path,
    requests: Path,
    output: Path,
) -> None:
    """Approve the independent reference for the exact task before dispatch.

    The trusted launcher creates the workload and provenance together. Check
    the original sample and cutoff before binding its private reference to the
    one fresh session and exact opaque request prepared for the Target.
    """
    scope = _read(capture)
    source = text(record(scope["execution"])["id"])
    payload = _read(reference)
    placement = record(payload["placement"])
    origin = record(payload["source"])
    memory_context = origin.get("conversion_version") == "memory-context-1"
    mapping = _read(provenance)
    dataset = record(mapping["dataset"])
    cutoff = record(origin["cutoff"])
    history, task = read_workload(workload)
    frame = last_frame(requests)
    if (
        origin["kind"] != "Benchmark"
        or origin["sample_locator"] != mapping["source_task_id"]
        or placement["slot"] != mapping["source_task_id"]
        or origin["dataset_revision"] != dataset["revision"]
        or origin["file_digest"] != dataset["digest"]
        or cutoff["session_count"] != mapping["session_count"]
        or cutoff["session_count"] != task.session_count
        or cutoff["original_time"] != task.original_time
    ):
        raise ValueError(
            "The frozen reference and workload provenance do not match"
        )
    if (
        frame["operation"] != "task"
        or frame["task_id"] != task.task_id
        or frame["task_id"] != mapping["task_id"]
        or frame["history_id"] != history.history_id
        or frame["question"] != task.question
        or (
            not memory_context
            and items(payload["texts"])[:1]
            != [f"Task requirement: {task.question}"]
        )
    ):
        raise ValueError(
            "The frozen reference and actual task request do not match"
        )
    session = text(frame["session_id"])
    profile = "context_coverage" if memory_context else "task_behavior"
    approval = check(
        binary,
        "approve",
        "-",
        data={
            "request_id": str(uuid4()),
            "preset": profile,
            "name": "Context coverage" if memory_context else "Task behavior",
            "source_id": source,
            "question": {"kind": "preset"},
            "mode": "selected",
            "investigation": {"trigger": "manual", "initial_evidence": []},
            "private": True,
            "basis": (
                text(payload.pop("approval_basis"))
                if memory_context
                else "The prospectively frozen official task and reference from this workload."
            ),
            "fact_supply_verified": memory_context,
        },
    )
    reference_data = check(
        binary,
        "import-reference",
        "-",
        data={
            **payload,
            "check": approval,
            "scope": source,
            "placement": {
                **placement,
                "task_input": {"session_id": session, "input": frame},
            },
            "request_id": str(uuid4()),
        },
    )
    save_private(
        output,
        {
            "check": approval,
            "data": reference_data["data"],
            "source": source,
            "reference_source": origin,
            "planned_session": session,
            "task_request_id": frame["request_id"],
            "registration_request_id": str(uuid4()),
            "subject_kind": "context_use" if memory_context else "task_result",
        },
    )


def register(
    binary: Path, plan: Path, journal: Path, responses: Path, output: Path
) -> None:
    """Bind the actual terminal event and retain the applicability and disposition."""
    evidence = _read(journal)
    approved = _read(plan)
    memory_context = approved["subject_kind"] == "context_use"

    def unresolved(gap: str) -> None:
        save_private(
            output,
            {"binding": approved, "outcome": "inconclusive", "gap": gap},
        )

    if memory_context and evidence["run"] is None:
        unresolved(
            "The authorized task was not correlated with a recorded run."
        )
        return
    run = record(evidence["run"])
    if memory_context and (
        run["result"] is None
        or record(run["result"])["outcome"] != "completed"
        or run["start"] is None
    ):
        unresolved(
            "The recorded task has no verified start and completed result."
        )
        return
    result = record(run["result"])
    if (
        run["source_id"] != approved["source"]
        or run["session_id"] != approved["planned_session"]
        or result["outcome"] != "completed"
    ):
        raise ValueError(
            "The authorized workload has no matching completed task"
        )
    observed = result["output"]
    if isinstance(observed, str):
        reply = last_frame(responses)
        if (
            reply["request_id"] != approved["task_request_id"]
            or observed != record(reply["result"])["answer"]
        ):
            raise ValueError(
                "The captured answer differs from the returned text"
            )
    if memory_context:
        contexts = list(map(record, items(run["contexts"])))
        if len(contexts) != 1 or run["contexts_truncated"]:
            unresolved("Expected exactly one observed decision invocation.")
            return
        event = contexts[0]
    else:
        event = result
    subject = {"source_id": run["source_id"], "event_id": event["event_id"]}
    start = record(run["start"])
    receipt = check(
        binary,
        "run",
        "-",
        data={
            "check": approved["check"],
            "subject": subject,
            "reference": {"kind": "Reuse", "data": approved["data"]},
            "expected_input": None,
            "confirm_applicability": True,
            "request_id": approved["registration_request_id"],
        },
    )
    report: dict[str, object] = {
        "binding": {
            **approved,
            "subject": subject,
            "task_start": {
                "source_id": run["source_id"],
                "event_id": start["event_id"],
            },
            "exported_through": evidence["through"],
        },
        "registration": receipt,
    }
    if memory_context:
        binding = record(report["binding"])
        binding["invocation_id"] = event["invocation_id"]
    if receipt["status"] == "pending":
        pending = check(binary, "pending", "--job-id", text(receipt["job_id"]))
        if (
            pending["subject"] != subject
            or pending["check"] != approved["check"]
            or pending["data"] != approved["data"]
        ):
            raise ValueError("The registered predicate has different evidence")
        report["pending"] = pending
    else:
        report["result"] = check(
            binary, "read-check", "--check-id", text(receipt["check_id"])
        )
    save_private(output, report)


def main() -> None:
    """Run the independent side of a replay before or after Target execution."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--memscope", type=Path, required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    begin = actions.add_parser("freeze")
    for name in (
        "capture",
        "reference",
        "provenance",
        "workload",
        "requests",
        "plan",
    ):
        begin.add_argument(name, type=Path)
    end = actions.add_parser("register")
    for name in ("plan", "journal", "responses", "output"):
        end.add_argument(name, type=Path)
    verify = actions.add_parser("review")
    verify.add_argument("check", type=Path)
    verify.add_argument("result", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "freeze":
            freeze(
                args.memscope,
                args.capture,
                args.reference,
                args.provenance,
                args.workload,
                args.requests,
                args.plan,
            )
        elif args.action == "register":
            register(
                args.memscope,
                args.plan,
                args.journal,
                args.responses,
                args.output,
            )
        else:
            report = _read(args.check)
            if "pending" in report:
                persist_review(
                    args.memscope,
                    record(report["registration"]),
                    record(report["pending"]),
                    args.result,
                    sys.stdin.buffer,
                )
            elif "result" in report:
                save_private(args.result, {"result": record(report["result"])})
            else:
                save_private(args.result, report)
    except (KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Independent task check unavailable: {error}\n")


if __name__ == "__main__":
    main()
