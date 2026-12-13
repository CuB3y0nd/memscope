"""Freeze and bind one private check around a real reference replay."""

import argparse
import json
import subprocess
from pathlib import Path
from uuid import uuid4

from benchmarks.evaluators.journal import save_private, spec
from benchmarks.inputs.json_fields import record, text


def freeze(
    binary: Path, capture: Path, reference: Path, requests: Path, output: Path
) -> None:
    """Approve the independent reference for the exact task before dispatch."""
    scope = record(json.loads(capture.read_text(encoding="utf-8")))
    source = text(record(scope["execution"])["id"])
    payload = record(json.loads(reference.read_text(encoding="utf-8")))
    placement = record(payload["placement"])
    task = None
    with requests.open(encoding="utf-8") as frames:
        for line in frames:
            if task is not None:
                raise ValueError("Expected one terminal task in the workload")
            frame = record(json.loads(line))
            if frame["operation"] == "task":
                task = frame
    if task is None:
        raise ValueError("The workload has no actual task request")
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
            "placement": {**placement, "task_input": task},
            "request_id": str(uuid4()),
        },
    )
    save_private(
        output, {"rule": rule, "data": reference_data["data"], "source": source}
    )


def register(
    binary: Path, plan: Path, journal: Path, responses: Path, output: Path
) -> None:
    """Bind a check to the actual terminal event and retain Core's disposition."""
    evidence = record(json.loads(journal.read_text(encoding="utf-8")))
    approved = record(json.loads(plan.read_text(encoding="utf-8")))
    run = record(evidence["run"])
    result = record(run["result"])
    if (
        run["source_id"] != approved["source"]
        or result["outcome"] != "completed"
    ):
        raise ValueError(
            "The authorized workload has no matching completed task"
        )
    observed = result["output"]
    if isinstance(observed, str):
        reply: dict[str, object] = {}
        with responses.open(encoding="utf-8") as frames:
            for line in frames:
                reply = record(json.loads(line))
        if observed != record(reply["result"])["answer"]:
            raise ValueError(
                "The captured answer differs from the returned text"
            )
    receipt = spec(
        binary,
        "run",
        "-",
        data={
            "rule": approved["rule"],
            "subject": {
                "source_id": run["source_id"],
                "event_id": result["event_id"],
            },
            "reference": {"kind": "Reuse", "data": approved["data"]},
            "expected_input": None,
            "confirm_applicability": True,
            "request_id": str(uuid4()),
        },
    )
    if receipt["status"] == "pending":
        review = spec(binary, "pending", "--job-id", text(receipt["job_id"]))
        save_private(output, {"registration": receipt, "pending": review})
    else:
        checked = spec(
            binary, "read-check", "--check-id", text(receipt["check_id"])
        )
        save_private(output, {"registration": receipt, "result": checked})


def main() -> None:
    """Run the independent side of a replay before or after Target execution."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--memscope", type=Path, required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    begin = actions.add_parser("freeze")
    for name in ("capture", "reference", "requests", "plan"):
        begin.add_argument(name, type=Path)
    end = actions.add_parser("register")
    for name in ("plan", "journal", "responses", "output"):
        end.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        if args.action == "freeze":
            freeze(
                args.memscope,
                args.capture,
                args.reference,
                args.requests,
                args.plan,
            )
        else:
            register(
                args.memscope,
                args.plan,
                args.journal,
                args.responses,
                args.output,
            )
    except (KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Independent task check unavailable: {error}\n")


if __name__ == "__main__":
    main()
