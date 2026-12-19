"""Replay prepared history batches with real Mem0 and register each write."""

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from benchmarks.application import ingestion_requests
from benchmarks.evaluators.fidelity.extraction import extraction_count
from benchmarks.evaluators.fidelity.scan import review
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import integer, items, record, text
from benchmarks.inputs.prepared import read_prepared
from benchmarks.run import ROOT, run_launcher


def coverage(journal: Path, planned: int) -> dict[str, object]:
    """Count observed extraction coverage independently of semantic outcomes."""
    evidence = record(json.loads(journal.read_bytes()))
    counts: Counter[str] = Counter()
    for row in map(record, items(evidence["events"])):
        payload = record(record(row["observation"])["payload"])
        if payload["kind"] == "mutation" and payload["change"] == "write":
            counts["confirmed_writes"] += 1
        if payload["kind"] != "operation" or payload["name"] != "extract":
            continue
        counts["observed_extractions"] += 1
        fragment = record(payload["output"])
        if field := record(row.get("content_evidence", {})).get(
            "extraction_response"
        ):
            fragment = record(field)
        if payload["status"] != "returned":
            counts["extraction_failed"] += 1
        elif fragment["status"] != "available":
            counts["extraction_output_incomplete"] += 1
        elif extraction_count(text(fragment["text"])) is None:
            counts["extraction_output_invalid"] += 1
        else:
            counts["extraction_output_valid"] += 1
    return {
        "planned_ingestions": planned,
        "ingestions_without_extraction_evidence": max(
            0, planned - counts["observed_extractions"]
        ),
        "capture_coverage": evidence["capture_coverage"],
        **counts,
    }


def replay(
    plan: Path,
    workloads: Path,
    output: Path,
    deadline: int,
    batch: int | None,
    *,
    approve_codex_egress: bool = False,
) -> int:
    """Run complete histories in frozen order, with a fresh store per history.

    A partial or failed history retains its private evidence and halts the scan.
    Explicit batch runs use the same order and isolation as the complete scan.
    """
    cohort = record(json.loads(plan.read_text(encoding="utf-8")))
    batches = items(cohort["batches"])
    if not batches or (batch is not None and not 1 <= batch <= len(batches)):
        raise ValueError("Choose an existing batch or replay the entire cohort")
    workloads = workloads.resolve()
    entries = []
    identities: set[str] = set()
    sessions = 0
    for batch_number, rows in enumerate(batches, 1):
        for entry_number, entry in enumerate(map(record, items(rows)), 1):
            identity = text(entry["history_id"])
            if identity in identities:
                raise ValueError("The cohort repeats an original history")
            identities.add(identity)
            path = (workloads / text(entry["workload"])).resolve()
            if not path.is_relative_to(workloads):
                raise ValueError(
                    "Prepared workload is outside the cohort directory"
                )
            history, task = read_prepared(path / "input.json")
            provenance = record(
                json.loads(
                    (path / "provenance.json").read_text(encoding="utf-8")
                )
            )
            with (path / "input.json").open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest()
            if (
                task is not None
                or len(history.sessions) != integer(entry["session_count"])
                or asdict(history.dataset) != cohort["dataset"]
                or provenance["source_history_id"] != identity
                or digest != text(entry["input_sha256"])
            ):
                raise ValueError("Workload and frozen cohort disagree")
            sessions += len(history.sessions)
            if batch is None or batch == batch_number:
                planned = sum(1 for _ in ingestion_requests(history))
                entries.append((batch_number, entry_number, path, planned))
    if len(identities) != integer(
        cohort["history_count"]
    ) or sessions != integer(cohort["session_count"]):
        raise ValueError(
            "The prepared histories do not cover the frozen cohort"
        )
    output.mkdir(mode=0o700)
    for batch_number, entry_number, path, planned in entries:
        destination = (
            output / f"batch-{batch_number:03d}" / f"history-{entry_number:03d}"
        )
        destination.mkdir(parents=True, mode=0o700)
        journal = destination / "journal.json"
        checks = destination / "checks.jsonl"
        status = run_launcher(
            [
                str(ROOT / "examples/benchmark-agent/replay.sh"),
                str(path / "input.json"),
                str(path / "provenance.json"),
                str(deadline),
                "",
                str(journal),
                "",
                "",
                "",
                "",
                "",
                str(checks),
            ]
        )
        summary: dict[str, object] = {"planned_ingestions": planned}
        if journal.exists():
            summary = coverage(journal, planned)
        save_private(
            destination / "status.json", {"replay_exit": status, **summary}
        )
        if status:
            return status
        if approve_codex_egress:
            review(checks, destination / "candidates.jsonl", max_requests=None)
    return 0


def main() -> None:
    """Run a frozen cohort without passing original datasets to the Target."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("workloads", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--batch", type=int, help="Run one batch by its one-based number."
    )
    parser.add_argument("--seconds-per-history", type=int, required=True)
    parser.add_argument(
        "--approve-codex-egress",
        action="store_true",
        help="Evaluate each completed public history with the signed-in Codex account.",
    )
    args = parser.parse_args()
    if args.seconds_per_history < 1:
        parser.error("Provide a positive replay deadline for each full history")
    try:
        raise SystemExit(
            replay(
                args.plan,
                args.workloads,
                args.output.resolve(),
                args.seconds_per_history,
                args.batch,
                approve_codex_egress=args.approve_codex_egress,
            )
        )
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Integrity scan failed: {error}\n")


if __name__ == "__main__":
    main()
