"""Register approved source-integrity checks for actual recorded writes."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

from benchmarks.evaluators.journal import private_output, save_private, spec
from benchmarks.evaluators.semantic.codex import (
    MAX_INPUT_BYTES,
    CodexSubscriptionReview,
)
from benchmarks.evaluators.semantic.prompt import METHOD_VERSION, predicate_text
from benchmarks.evaluators.semantic.review import check_witnesses
from benchmarks.inputs.json_fields import items, record, text

_RULE = Path(__file__).resolve().parents[1] / "rules/source-integrity.mspec"
_MAX_CHECK_LINE_BYTES = 256 * 1024


def freeze(binary: Path, capture: Path, output: Path) -> None:
    """Approve the rule before exposing the Target to the workload."""
    config = record(json.loads(capture.read_text(encoding="utf-8")))
    source = text(record(config["backend"])["id"])
    rule = spec(
        binary,
        "approve",
        str(_RULE),
        "--rule",
        "source_integrity",
        "--source",
        source,
        "--private",
        "--basis",
        "Check actual committed writes against their verified extraction sources. "
        "Ambiguous and conflicting claims remain inconclusive.",
    )
    save_private(output, {"source": source, "rule": rule})


def register(binary: Path, approval: Path, journal: Path, output: Path) -> None:
    """Keep every observed write in Journal order, including unresolved ones."""
    admitted = record(json.loads(approval.read_text(encoding="utf-8")))
    replay = record(json.loads(journal.read_text(encoding="utf-8")))
    rule = record(admitted["rule"])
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
            receipt = spec(
                binary,
                "run",
                "-",
                data={
                    "rule": rule,
                    "subject": subject,
                    "expected_input": None,
                    "request_id": str(uuid4()),
                },
            )
            if receipt["status"] == "pending":
                detail = spec(
                    binary, "pending", "--job-id", text(receipt["job_id"])
                )
                if detail["subject"] != subject or detail["rule"] != rule:
                    raise ValueError(
                        "A pending predicate refers to a different write"
                    )
            else:
                detail = spec(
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


def review(checks: Path, output: Path, max_requests: int | None) -> None:
    """Evaluate a frozen scan artifact without treating model answers as proof.

    A failed turn stops the batch and leaves earlier candidates available for
    independent verification. The output cannot replace an earlier attempt.
    """
    runner = CodexSubscriptionReview(reasoning="medium")
    requests: list[tuple[dict[str, object], dict[str, object], int]] = []
    with checks.open("rb") as source:
        while line := source.readline(_MAX_CHECK_LINE_BYTES + 1):
            if len(line) > _MAX_CHECK_LINE_BYTES or not line.endswith(b"\n"):
                raise ValueError("Expected one bounded check record per line")
            row = record(json.loads(line))
            if row["status"] != "pending":
                continue
            pending = record(row["check"])
            if (
                pending["subject"] != row["subject"]
                or pending["data"] is not None
            ):
                raise ValueError(
                    "The pending workload does not match its write"
                )
            [predicate] = items(pending["requests"])
            request = record(predicate)
            if request["kind"] != "entails":
                raise ValueError(
                    "Source integrity requires the fixed entailment predicate"
                )
            _, slots = predicate_text(request, max_bytes=MAX_INPUT_BYTES)
            text(row["extraction_event_id"])
            requests.append((pending, request, slots))
            if max_requests is not None and len(requests) > max_requests:
                raise ValueError(
                    "The cohort exceeds the approved request count"
                )
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as sink:
        for pending, request, slots in requests:
            metadata = {
                "subject": pending["subject"],
                "job_id": pending["job_id"],
                "request_sha256": pending["request_sha256"],
                "method_version": METHOD_VERSION,
            }
            try:
                response, method = runner.decide(request)
                verdict, witnesses = check_witnesses(response, slots)
            except OSError, ValueError, subprocess.TimeoutExpired:
                sink.write(
                    json.dumps({**metadata, "status": "unresolved"}) + "\n"
                )
                raise
            sink.write(
                json.dumps(
                    {
                        **metadata,
                        "candidate": verdict,
                        "witnesses": witnesses,
                        "turn": method,
                    }
                )
                + "\n"
            )
            sink.flush()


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
        "--approve-codex-egress",
        action="store_true",
        help="Allow this batch of public evidence to use the local Codex account.",
    )
    args = parser.parse_args()
    try:
        if args.action == "freeze":
            freeze(args.memscope, args.capture, args.output)
        elif args.action == "register":
            register(args.memscope, args.approval, args.journal, args.output)
        else:
            if not args.approve_codex_egress or args.max_requests < 1:
                parser.error(
                    "The semantic batch needs Codex egress approval and a positive request count"
                )
            review(args.checks, args.output, args.max_requests)
    except (KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Source-integrity check failed: {error}\n")


if __name__ == "__main__":
    main()
