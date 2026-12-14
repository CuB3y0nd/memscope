"""Verify the authority and completeness of one actual decision invocation."""

import json
from pathlib import Path

from fixtures.selected_checks import spec, spec_json
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    context_payload,
    request,
    submit,
)

from cases.queries.checks import identity, run_body

RULE = (
    Path(__file__).resolve().parents[5]
    / "benchmarks/rules/memory-context-sufficiency.mspec"
)
FACT = "The key is upstairs."


def check_case(
    rule: WireObject,
    mode: str,
    expected: str,
    *,
    facts: tuple[str, ...] = (FACT,),
) -> None:
    """Freeze the requirement before observing independent evidence for one task."""
    session, run, producer, epoch = (identity() for _ in range(4))
    task = {"request_id": identity(), "question": "Where is the key?"}
    reference = spec_json(
        "import-reference",
        {
            "rule": rule,
            "scope": EXECUTION_SOURCE,
            "texts": list(facts),
            "source": {
                "kind": "Benchmark",
                "dataset_revision": "fixture",
                "file_digest": "a" * 64,
                "sample_locator": "fixture-task",
                "annotation_locator": "fixture-turn",
                "cutoff": {"session_count": 1, "original_time": None},
                "conversion_version": "fixture-1",
            },
            "placement": {
                "kind": "Planned",
                "slot": "fixture-task",
                "task_input": {"session_id": session, "input": task},
            },
            "request_id": identity(),
        },
    )

    def event(sequence: int, payload: WireObject) -> WireObject:
        return {
            "event_id": identity(),
            "session_id": session,
            "run_id": run,
            "producer_id": producer,
            "producer_epoch": epoch,
            "sequence": str(sequence),
            "payload": payload,
        }

    fragment = FACT if mode == "present" else "The house has a blue door."
    native, recall_id = identity(), identity()
    hits = [{"native_id": native, "text": fragment}]
    if mode == "absent":
        hits.append({"native_id": identity(), "text": FACT})
    submit(
        [
            {
                "event_id": recall_id,
                "operation_id": identity(),
                "session_id": session,
                "run_id": run,
                "payload": {
                    "kind": "retrieval",
                    "query": task["question"],
                    "hits": hits,
                },
            }
        ],
        INGEST_TOKEN,
    )
    context = context_payload(
        fragment,
        {
            "source_id": SOURCE_ID,
            "event_id": identity() if mode == "invalid_origin" else recall_id,
            "position": 0,
            "native_id": native,
        },
    )
    context["mapping_coverage"] = "partial" if mode == "partial" else "complete"
    if mode != "withheld":
        context["request"] = {
            "status": "available",
            "text": json.dumps({"messages": [{"content": fragment}]}),
        }
    invocation = event(1, context)
    events = [
        event(
            0,
            {
                "kind": "task_started",
                "input": {"status": "available", "text": json.dumps(task)},
            },
        ),
        invocation,
    ]
    if mode == "multiple":
        events.append(event(2, {**context, "invocation_id": identity()}))
    events.append(
        event(
            3 if mode in ("multiple", "sequence_gap") else 2,
            {"kind": "task_result", "outcome": "completed"},
        )
    )
    submit(events, EXECUTION_TOKEN)
    subject = {
        "source_id": EXECUTION_SOURCE,
        "event_id": invocation["event_id"],
    }
    registered = spec_json(
        "run",
        run_body(
            rule,
            subject,
            reference={"kind": "Reuse", "data": reference["data"]},
            confirm_applicability=True,
        ),
    )
    if expected == "inconclusive":
        assert registered["status"] == "evaluated"
        checked = spec("read-check", "--check-id", registered["check_id"])
        assert checked["gaps"]
    else:
        if registered["status"] != "pending":
            observed = spec("read-check", "--check-id", registered["check_id"])
            raise AssertionError((mode, observed["outcome"], observed["gaps"]))
        pending = spec("pending", "--job-id", registered["job_id"])
        assert pending["requests"] == [
            {"kind": "entails", "premises": [fragment], "claim": FACT}
        ]
        checked = spec_json(
            "verify",
            {
                "request_sha256": pending["request_sha256"],
                "decisions": [
                    {
                        "holds": expected == "satisfied",
                        "witnesses": [0] if expected == "satisfied" else [],
                        "basis": "Compare the exact fixture fragment with the explicit fact.",
                    }
                ],
            },
            "--job-id",
            registered["job_id"],
        )
    assert checked["outcome"] == expected and checked["subject"] == subject
    request(f"checks/{checked['check_id']}", 404, token=READ_TOKEN)


def main() -> None:
    """Exercise independent verification and deny unsupported absence claims."""
    rule = spec(
        "approve",
        str(RULE),
        "--rule",
        "memory_context_sufficiency",
        "--source",
        EXECUTION_SOURCE,
        "--basis",
        "The fixture's one model request must receive the key location from memory.",
        "--private",
        "--fact-supply",
        "--allow-empty-reference",
    )
    check_case(rule, "present", "satisfied")
    check_case(rule, "absent", "violated")
    check_case(rule, "partial", "inconclusive", facts=())
    for mode in (
        "partial",
        "withheld",
        "multiple",
        "sequence_gap",
        "invalid_origin",
    ):
        check_case(rule, mode, "inconclusive")
    print(
        "Memory context checks verified positive, negative and incomplete evidence."
    )


if __name__ == "__main__":
    main()
