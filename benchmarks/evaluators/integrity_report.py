"""Summarize scan progress and evidence without exposing private run identifiers."""

import argparse
import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from benchmarks.inputs.json_fields import integer, items, record, text


def _object(path: Path) -> dict[str, object]:
    """Read an owner-side artifact already published by the scanner."""
    return record(json.loads(path.read_bytes()))


def _lines(path: Path) -> Iterator[dict[str, object]]:
    """Read complete records while an active evaluator appends decisions."""
    if path.exists():
        with path.open("rb") as source:
            for line in source:
                if line.endswith(b"\n"):
                    yield record(json.loads(line))


def summarize(plan: Path, replay: Path) -> dict[str, object]:
    """Count the planned histories, actual checks, and scoped semantic results.

    A candidate can contribute to the report only once and only when its
    request digest and subject match the original Journal preparation. It
    never counts as an independently verified violation.
    """
    cohort = _object(plan)
    counts: Counter[str] = Counter()
    for batch_index, batch in enumerate(items(cohort["batches"]), 1):
        for entry_index, entry in enumerate(map(record, items(batch)), 1):
            result = (
                replay
                / f"batch-{batch_index:03d}"
                / f"history-{entry_index:03d}"
            )
            status = result / "status.json"
            if not status.is_file():
                counts[
                    "active_histories"
                    if result.is_dir()
                    else "unstarted_histories"
                ] += 1
                continue
            native = _object(status)
            if native["replay_exit"] != 0:
                counts["failed_histories"] += 1
                continue
            counts["replayed_histories"] += 1
            counts["replayed_sessions"] += integer(entry["session_count"])
            for key in (
                "planned_ingestions",
                "confirmed_writes",
                "ingestions_without_extraction_evidence",
                "extraction_output_incomplete",
                "extraction_output_invalid",
                "extraction_failed",
            ):
                counts[key] += integer(native.get(key, 0))
            pending: dict[str, dict[str, object]] = {}
            for row in _lines(result / "checks.jsonl"):
                check = record(row["check"])
                if row["status"] == "pending":
                    job = text(check["job_id"])
                    if job in pending:
                        raise ValueError(
                            "A write's pending check appears more than once"
                        )
                    pending[job] = check
                else:
                    counts[f"verified_{text(check['outcome'])}"] += 1
            for candidate in _lines(result / "candidates.jsonl"):
                check = pending.pop(text(candidate["job_id"]))
                if (
                    check["subject"] != candidate["subject"]
                    or check["request_sha256"] != candidate["request_sha256"]
                ):
                    raise ValueError(
                        "A candidate differs from its frozen predicate"
                    )
                if candidate.get("status") == "unresolved":
                    counts["evaluator_unavailable"] += 1
                else:
                    verdict = text(candidate["candidate"])
                    if verdict not in (
                        "supported",
                        "unsupported",
                        "inconclusive",
                    ):
                        raise ValueError("Unknown semantic candidate verdict")
                    counts[f"candidate_{verdict}"] += 1
            counts["awaiting_evaluation"] += len(pending)
    return {
        "planned_histories": cohort["history_count"],
        "planned_sessions": cohort["session_count"],
        **counts,
    }


def main() -> None:
    """Print aggregate progress from an active or completed local cohort."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("replay", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(summarize(args.plan, args.replay), indent=2))
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Integrity report failed: {error}\n")


if __name__ == "__main__":
    main()
