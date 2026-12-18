"""Register approved source-integrity checks for actual recorded writes."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

from benchmarks.evaluators.integrity_inputs import Turn, plan_turns
from benchmarks.evaluators.journal import check as check_command
from benchmarks.evaluators.journal import private_output, save_private
from benchmarks.evaluators.semantic.codex import (
    CodexSubscriptionReview,
    InvalidCandidate,
)
from benchmarks.evaluators.semantic.prompt import METHOD_VERSION
from benchmarks.evaluators.semantic.review import check_witnesses
from benchmarks.inputs.json_fields import items, record, text


def freeze(binary: Path, capture: Path, output: Path) -> None:
    """Approve the registered check before exposing the Target to the workload."""
    config = record(json.loads(capture.read_text(encoding="utf-8")))
    source = text(record(config["backend"])["id"])
    approval = check_command(
        binary,
        "approve",
        "-",
        data={
            "request_id": str(uuid4()),
            "preset": "source_fidelity",
            "name": "Memory integrity",
            "question": {"kind": "preset"},
            "source_id": source,
            "mode": "selected",
            "investigation": {"trigger": "manual", "initial_evidence": []},
            "private": True,
            "replaces": None,
        },
    )
    save_private(output, {"source": source, "check": approval})


def register(binary: Path, approved: Path, journal: Path, output: Path) -> None:
    """Keep every observed write in Journal order, including unresolved ones."""
    admitted = record(json.loads(approved.read_text(encoding="utf-8")))
    replay = record(json.loads(journal.read_text(encoding="utf-8")))
    approval = record(admitted["check"])
    source = text(admitted["source"])
    with private_output(output) as sink:
        for raw in reversed(items(replay["events"])):
            row = record(raw)
            event = record(row["observation"])
            payload = record(event["payload"])
            if payload["kind"] != "mutation" or payload["change"] != "write":
                continue
            if row["source_id"] != source:
                raise ValueError(
                    "A committed write is outside the approved source"
                )
            subject = {"source_id": source, "event_id": text(event["event_id"])}
            receipt = check_command(
                binary,
                "run",
                "-",
                data={
                    "check": approval,
                    "subject": subject,
                    "expected_input": None,
                    "request_id": str(uuid4()),
                },
            )
            if receipt["status"] == "pending":
                detail = check_command(
                    binary, "pending", "--job-id", text(receipt["job_id"])
                )
                if detail["subject"] != subject or detail["check"] != approval:
                    raise ValueError(
                        "A pending predicate refers to a different write"
                    )
            else:
                detail = check_command(
                    binary,
                    "read-check",
                    "--check-id",
                    text(receipt["check_id"]),
                )
            sink.write(
                json.dumps(
                    {
                        "subject": subject,
                        "extraction_event_id": payload.get(
                            "extraction_event_id"
                        ),
                        "position": row["position"],
                        "status": receipt["status"],
                        "check": detail,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )


def review(
    checks: Path,
    output: Path,
    max_requests: int | None,
    *,
    shared: bool = False,
    journal: Path | None = None,
    binary: Path | None = None,
) -> None:
    """Evaluate a frozen scan artifact without treating model answers as proof.

    The cap counts individual check candidates in either mode. A failed
    turn leaves all its checks unresolved and stops the review. The output
    cannot replace an earlier attempt.
    """
    if shared and (journal is None or binary is None):
        raise ValueError(
            "Shared review requires the export and its live Journal"
        )
    runner = CodexSubscriptionReview(reasoning="medium")
    turns = plan_turns(
        checks, max_checks=max_requests, shared=shared, journal=journal
    )
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as sink:
        for turn_index, turn in enumerate(turns):
            metadata = [
                {
                    "subject": check.subject,
                    "job_id": check.job_id,
                    "request_sha256": check.request_sha256,
                    "method_version": METHOD_VERSION,
                    "turn_index": turn_index,
                }
                for check in turn.checks
            ]
            try:
                if shared and binary is not None:
                    _verify_pending(binary, turn)
                results = _review_turn(runner, turn)
            except (
                KeyError,
                OSError,
                ValueError,
                subprocess.TimeoutExpired,
            ) as error:
                if isinstance(error, InvalidCandidate):
                    metadata[0]["turn"] = error.usage
                for fields in metadata:
                    sink.write(
                        json.dumps({**fields, "status": "unresolved"}) + "\n"
                    )
                raise
            for fields, result in zip(metadata, results, strict=True):
                sink.write(json.dumps({**fields, **result}) + "\n")
            sink.flush()


def _verify_pending(binary: Path, turn: Turn) -> None:
    """Reauthorize and bind each scheduled claim against Core before egress."""
    for check in turn.checks:
        pending = check_command(binary, "pending", "--job-id", check.job_id)
        if pending != {
            "job_id": check.job_id,
            "check": check.approval,
            "subject": check.subject,
            "through": check.through,
            "data": None,
            "request_sha256": check.request_sha256,
            "requests": [check.predicate],
        }:
            raise ValueError(
                "Exported inputs differ from the authorized pending check"
            )


def _review_turn(
    runner: CodexSubscriptionReview, turn: Turn
) -> list[dict[str, object]]:
    """Associate each verdict with its job, with usage recorded once per turn."""
    if len(turn.checks) == 1:
        response, method = runner.decide(turn.checks[0].predicate)
        verdict, witnesses = check_witnesses(response, len(turn.premises))
        return [{"candidate": verdict, "witnesses": witnesses, "turn": method}]
    checked, usage = runner.decide_shared(turn.premises, turn.claims)
    answers: list[dict[str, object]] = [
        {
            "candidate": result.verdict,
            "witnesses": result.witnesses,
            "basis": result.basis,
        }
        for result in checked
    ]
    answers[0]["turn"] = {**usage, "shared_claims": len(turn.checks)}
    return answers


def _input_estimate(turns: tuple[Turn, ...]) -> dict[str, int]:
    """Measure serialized provider input, excluding instructions and framing."""
    return {
        "candidate_checks": sum(len(turn.checks) for turn in turns),
        "turns": len(turns),
        "input_bytes": sum(
            len(turn.payload().encode("utf-8")) for turn in turns
        ),
    }


def main() -> None:
    """Run the approved workload's before and after phases as the owner."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--memscope", type=Path, default=Path("target/debug/memscope")
    )
    commands = parser.add_subparsers(dest="action", required=True)
    before = commands.add_parser("freeze")
    before.add_argument("capture", type=Path)
    before.add_argument("output", type=Path)
    after = commands.add_parser("register")
    after.add_argument("approval", type=Path)
    after.add_argument("journal", type=Path)
    after.add_argument("output", type=Path)
    semantic = commands.add_parser("review")
    semantic.add_argument("checks", type=Path)
    semantic.add_argument("output", type=Path)
    semantic.add_argument("--max-requests", type=int, required=True)
    semantic.add_argument(
        "--shared-inputs",
        action="store_true",
        help="Compare grouped claims with the per-write evaluation baseline.",
    )
    semantic.add_argument(
        "--approve-codex-egress",
        action="store_true",
        help="Allow this batch of public evidence to use the local Codex account.",
    )
    semantic.add_argument(
        "--journal",
        type=Path,
        help="Journal export from the same scan. Required with --shared-inputs.",
    )
    estimate = commands.add_parser(
        "estimate-input",
        help="Compare exact input sizes locally without model calls.",
    )
    estimate.add_argument("checks", type=Path)
    estimate.add_argument("--journal", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.action == "freeze":
            freeze(args.memscope, args.capture, args.output)
        elif args.action == "register":
            register(args.memscope, args.approval, args.journal, args.output)
        elif args.action == "estimate-input":
            shared_turns = plan_turns(
                args.checks, max_checks=None, shared=True, journal=args.journal
            )
            individual_turns = tuple(
                Turn((check,), turn.premises)
                for turn in shared_turns
                for check in turn.checks
            )
            print(
                json.dumps(
                    {
                        "individual": _input_estimate(individual_turns),
                        "shared": _input_estimate(shared_turns),
                    },
                    indent=2,
                )
            )
        else:
            if not args.approve_codex_egress or args.max_requests < 1:
                parser.error(
                    "The semantic batch needs Codex egress approval and a positive request count"
                )
            if args.shared_inputs and args.journal is None:
                parser.error(
                    "--shared-inputs requires the source Journal export"
                )
            review(
                args.checks,
                args.output,
                args.max_requests,
                shared=args.shared_inputs,
                journal=args.journal,
                binary=args.memscope,
            )
    except (KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Source-integrity check failed: {error}\n")


if __name__ == "__main__":
    main()
