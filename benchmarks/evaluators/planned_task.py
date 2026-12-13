"""Freeze and bind one private check around a real reference replay."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from benchmarks.application import last_frame
from benchmarks.evaluators.journal import private_output, save_private, spec
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.prepared import read_workload

_MAX_ARTIFACT_BYTES = 8 * 1024 * 1024
_MAX_REVIEW_BYTES = 8 * 1024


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
        or items(payload["texts"])[:1] != [f"Task requirement: {task.question}"]
    ):
        raise ValueError(
            "The frozen reference and actual task request do not match"
        )
    session = text(frame["session_id"])
    rule = spec(
        binary,
        "approve",
        str(Path("benchmarks/rules/task-behavior.mspec").resolve()),
        "--rule",
        "task_behavior",
        "--source",
        source,
        "--private",
        "--basis",
        "The prospectively frozen official task and reference from this workload.",
    )
    reference_data = spec(
        binary,
        "import-reference",
        "-",
        data={
            **payload,
            "rule": rule,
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
            "rule": rule,
            "data": reference_data["data"],
            "source": source,
            "reference_source": origin,
            "planned_session": session,
            "task_request_id": frame["request_id"],
            "registration_request_id": str(uuid4()),
        },
    )


def register(
    binary: Path, plan: Path, journal: Path, responses: Path, output: Path
) -> None:
    """Bind the actual terminal event and retain the applicability and disposition."""
    evidence = _read(journal)
    approved = _read(plan)
    run = record(evidence["run"])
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
    subject = {"source_id": run["source_id"], "event_id": result["event_id"]}
    start = record(run["start"])
    receipt = spec(
        binary,
        "run",
        "-",
        data={
            "rule": approved["rule"],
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
    if receipt["status"] == "pending":
        pending = spec(binary, "pending", "--job-id", text(receipt["job_id"]))
        if (
            pending["subject"] != subject
            or pending["rule"] != approved["rule"]
            or pending["data"] != approved["data"]
        ):
            raise ValueError("The registered predicate has different evidence")
        report["pending"] = pending
    else:
        report["result"] = spec(
            binary, "read-check", "--check-id", text(receipt["check_id"])
        )
    save_private(output, report)


def _review_object(fields: list[tuple[str, object]]) -> dict[str, object]:
    """Preserve unambiguous reviewer intent before forwarding JSON to Core."""
    value = dict(fields)
    if len(value) != len(fields):
        raise ValueError("The independent review contains duplicate fields")
    return value


def review(
    binary: Path, artifact: Path, output: Path, reviewer: BinaryIO
) -> None:
    """Store one independent review and read it back before Journal teardown.

    The reviewer supplies the exact pending request digest and explicit
    decisions. Core rechecks the frozen evidence and current authorization.
    Both the submitted decision and the stored result stay in private evidence.
    """
    report = _read(artifact)
    registration = record(report["registration"])
    if registration["status"] != "pending":
        raise ValueError("The replay has no pending semantic check to review")
    pending = record(report["pending"])
    job = text(registration["job_id"])
    if pending["job_id"] != job:
        raise ValueError("The pending check does not match the registered job")
    if output.exists():
        raise ValueError("The review output already exists")
    raw = reviewer.readline(_MAX_REVIEW_BYTES + 1)
    if not raw or len(raw) > _MAX_REVIEW_BYTES:
        raise ValueError("Provide one bounded JSON line of verified decisions")
    verification = record(json.loads(raw, object_pairs_hook=_review_object))
    if verification.get("request_sha256") != pending["request_sha256"]:
        raise ValueError(
            "The independent review request does not match the pending check"
        )
    if any(
        set(record(decision)) != {"holds", "witnesses", "basis"}
        for decision in items(verification["decisions"])
    ):
        raise ValueError(
            "Each review decision requires explicit holds, witnesses, and basis"
        )
    # Open the receipt before writing to the Journal. Preserve the committed
    # response even if the separate read-back cannot complete.
    with private_output(output) as receipt:
        verified = spec(
            binary, "verify", "-", "--job-id", job, data=verification
        )
        json.dump(
            {"verification": verification, "result": verified},
            receipt,
            ensure_ascii=False,
        )
        receipt.write("\n")
    stored = spec(
        binary, "read-check", "--check-id", text(verified["check_id"])
    )
    if stored != verified:
        raise ValueError("The stored check differs from the verified result")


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
            review(args.memscope, args.check, args.result, sys.stdin.buffer)
    except (KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Independent task check unavailable: {error}\n")


if __name__ == "__main__":
    main()
