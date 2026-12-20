"""Finalize an independently reviewed predicate in its original Journal."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import BinaryIO

from benchmarks.evaluators.investigation.finding_summary import summarize
from benchmarks.evaluators.journal import check, private_output
from benchmarks.evaluators.providers.llama_cpp import LlamaCppModel
from benchmarks.inputs.json_fields import items, record, text

_MAX_REVIEW_BYTES = 8 * 1024


def _review_object(fields: list[tuple[str, object]]) -> dict[str, object]:
    """Preserve unambiguous reviewer intent before forwarding JSON to Core."""
    value = dict(fields)
    if len(value) != len(fields):
        raise ValueError("The independent review contains duplicate fields")
    return value


def persist_review(
    binary: Path,
    registration: dict[str, object],
    pending: dict[str, object],
    output: Path,
    reviewer: BinaryIO,
    *,
    approve_summary_egress: bool = False,
    local_model: LlamaCppModel | None = None,
    database: str | None = None,
) -> None:
    """Store one independent review and read it back before Journal teardown.

    The reviewer supplies the exact pending request digest and explicit
    decisions. Core rechecks the frozen evidence and current authorization.
    Both the submitted decision and the stored result stay in private evidence.
    A selected local model or explicit egress approval generates a headline
    from the public reason. If generation fails, the pending review can still
    be submitted through the original offline entry point.
    """
    if registration["status"] != "pending":
        raise ValueError("The replay has no pending semantic check to review")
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
    decisions = items(verification["decisions"])
    if any(
        set(record(decision)) != {"holds", "witnesses", "basis"}
        for decision in decisions
    ):
        raise ValueError(
            "Each review decision requires explicit holds, witnesses, and basis"
        )
    # Open the receipt before writing to the Journal. Preserve the committed
    # response even if the separate read-back cannot complete.
    with private_output(output) as receipt:
        report: dict[str, object] = {}
        if approve_summary_egress or local_model is not None:
            publication = verification.get("publication")
            if publication is None or not any(
                record(decision)["holds"] is False for decision in decisions
            ):
                raise ValueError(
                    "Headlines require a reviewed public violation"
                )
            approved = record(publication)
            reason = text(approved["reason"])
            headline, usage = summarize(reason, local=local_model)
            verification["publication"] = {
                **approved,
                "reason": f"{headline}\n{reason}",
            }
            report["headline_generation"] = usage
        verified = check(
            binary,
            "verify",
            {"job_id": job, "decision": verification},
            database=database,
        )
        json.dump(
            {**report, "verification": verification, "result": verified},
            receipt,
            ensure_ascii=False,
        )
        receipt.write("\n")
    stored = check(
        binary, "read", text(verified["check_id"]), database=database
    )
    if stored != verified:
        raise ValueError("The stored check differs from the verified result")


def main() -> None:
    """Publish a reviewed Finding with an explicitly dispatched model headline."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--worker", type=Path, default=Path("target/debug/memscope-worker")
    )
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    provider = parser.add_mutually_exclusive_group(required=True)
    provider.add_argument(
        "--approve-summary-egress",
        action="store_true",
        help="Share only publication.reason with Codex for one headline",
    )
    provider.add_argument(
        "--local-model", help="Alias on the local llama.cpp router"
    )
    parser.add_argument("--local-digest", help="SHA-256 of the installed GGUF")
    args = parser.parse_args()
    if (args.local_model is None) != (args.local_digest is None):
        parser.error(
            "A local headline model requires both its alias and digest"
        )
    local = (
        LlamaCppModel(args.local_model, args.local_digest)
        if args.local_model is not None
        else None
    )
    try:
        pending = check(args.worker, "pending", args.job_id)
        persist_review(
            args.worker,
            {"status": "pending", "job_id": args.job_id},
            pending,
            args.output,
            sys.stdin.buffer,
            approve_summary_egress=args.approve_summary_egress,
            local_model=local,
        )
    except (KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Finding review unavailable: {error}\n")


if __name__ == "__main__":
    main()
