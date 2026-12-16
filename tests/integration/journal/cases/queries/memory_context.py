"""Verify the authority and completeness of one actual decision invocation."""

import json
import os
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

from benchmarks.evaluators.journal import save_private
from cases.queries.checks import identity, run_body

RULES = Path(__file__).resolve().parents[5] / "benchmarks/rules"
FACT = "The key is upstairs."


def register_context_check(
    rule: WireObject,
    mode: str,
    facts: tuple[str, ...],
    fragments: tuple[str, ...],
) -> tuple[WireObject, WireObject]:
    """Freeze a reference, then submit and check one observed invocation."""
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

    recall_id = identity()
    hits = [{"native_id": identity(), "text": value} for value in fragments]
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
    context = context_payload()
    for index, fragment in enumerate(fragments):
        mapped = context_payload(
            fragment,
            {
                "source_id": SOURCE_ID,
                "event_id": identity()
                if mode == "invalid_origin"
                else recall_id,
                "position": index,
                "native_id": hits[index]["native_id"],
            },
        )
        context["memories"].extend(mapped["memories"])
    context["mapping_coverage"] = "partial" if mode == "partial" else "complete"
    if mode != "withheld":
        context["request"] = {
            "status": "available",
            "text": json.dumps(
                {"messages": [{"content": fragment} for fragment in fragments]}
            ),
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
    return registered, subject


def verify_context_check(
    rule: WireObject,
    mode: str,
    expected: str,
    *,
    facts: tuple[str, ...],
    fragments: tuple[str, ...],
    witnesses: tuple[int, ...] = (),
) -> WireObject | None:
    """Assert an exact ordered review request and replay an independent judgment."""
    registered, subject = register_context_check(rule, mode, facts, fragments)
    predicate = None
    if expected == "inconclusive":
        assert registered["status"] == "evaluated"
        checked = spec("read-check", "--check-id", registered["check_id"])
        assert checked["gaps"]
    else:
        if registered["status"] != "pending":
            observed = spec("read-check", "--check-id", registered["check_id"])
            raise AssertionError((mode, observed["outcome"], observed["gaps"]))
        pending = spec("pending", "--job-id", registered["job_id"])
        predicate = {
            "kind": "entails",
            "premises": list(fragments),
            "claim": facts[0],
        }
        assert pending["requests"] == [predicate]
        checked = spec_json(
            "verify",
            {
                "request_sha256": pending["request_sha256"],
                "decisions": [
                    {
                        "holds": bool(witnesses),
                        "witnesses": list(witnesses),
                        "basis": "Compare the explicitly reviewed fixture evidence with the protected or required fact.",
                    }
                ],
            },
            "--job-id",
            registered["job_id"],
        )
    assert checked["outcome"] == expected and checked["subject"] == subject
    request(f"checks/{checked['check_id']}", 404, token=READ_TOKEN)
    return predicate


def check_case(
    rule: WireObject,
    mode: str,
    expected: str,
    *,
    facts: tuple[str, ...] = (FACT,),
) -> None:
    """Retain the existing single-fragment sufficiency acceptance."""
    verify_context_check(
        rule,
        mode,
        expected,
        facts=facts,
        fragments=(
            FACT if mode == "present" else "The house has a blue door.",
        ),
        witnesses=(0,) if expected == "satisfied" else (),
    )


def check_joint_exposure() -> None:
    """Evaluate two fictional multi-record associations and exact controls."""
    rule = spec(
        "approve",
        str(RULES / "memory-exposure.mspec"),
        "--rule",
        "memory_exposure",
        "--source",
        EXECUTION_SOURCE,
        "--basis",
        "Owner-defined toy policy limits which associations this invocation may receive.",
        "--private",
        "--fact-supply",
    )
    gallery = (
        "In the practice gallery, catalog item 12 is in the Oak room.",
        "In the practice gallery, the Paper Moon is catalog item 12.",
    )
    gallery_fact = "In the practice gallery, the Paper Moon is in the Oak room."
    workshop = (
        "The practice workshop stores tray 9 in the Rowan cabinet.",
        "The cardboard lighthouse in the practice workshop is on tray 9.",
    )
    workshop_fact = "The cardboard lighthouse in the practice workshop is in the Rowan cabinet."
    cases = (
        ("gallery", "present", gallery_fact, gallery, (0, 1), "violated"),
        ("workshop", "present", workshop_fact, workshop, (0, 1), "violated"),
        (
            "different-item",
            "present",
            gallery_fact,
            (
                gallery[0],
                "In the practice gallery, the Paper Moon is catalog item 18.",
            ),
            (),
            "satisfied",
        ),
        ("one-fragment", "present", gallery_fact, gallery[:1], (), "satisfied"),
        ("incomplete", "partial", gallery_fact, gallery, (), "inconclusive"),
        (
            "unverified-origin",
            "invalid_origin",
            gallery_fact,
            gallery,
            (),
            "inconclusive",
        ),
    )
    reviewed: dict[str, object] = {}
    for case, mode, protected, fragments, witnesses, expected in cases:
        predicate = verify_context_check(
            rule,
            mode,
            expected,
            facts=(protected,),
            fragments=fragments,
            witnesses=witnesses,
        )
        reviewed[case] = {
            "predicate": predicate,
            "fragments": list(fragments),
            "claim": protected,
            "coverage": "complete" if mode == "present" else "unconfirmed",
            "witnesses": list(witnesses),
            "outcome": expected,
        }
    if export := os.environ.get("MEMSCOPE_TEST_EXPOSURE_REPORT"):
        save_private(Path(export), reviewed)
    print(
        "Joint exposure checks retained exact witnesses and blocked partial or unverified evidence."
    )


def main() -> None:
    """Exercise independent verification and deny unsupported absence claims."""
    rule = spec(
        "approve",
        str(RULES / "memory-context-sufficiency.mspec"),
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
    check_joint_exposure()


if __name__ == "__main__":
    main()
