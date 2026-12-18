"""Review a held source fact against one reference replay's Journal evidence."""

import argparse
import json
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

from benchmarks.evaluators.coverage import has_capture_gap
from benchmarks.evaluators.fidelity.extraction import extraction_texts
from benchmarks.inputs.json_fields import items, record, text

type Review = tuple[int, ...] | Literal["omitted"] | None


class ExtractionReview(TypedDict):
    """A reviewer decision and the exact extraction evidence that supports it."""

    source_locator: str
    fact: str
    method: str
    method_version: int
    journal_through: str
    source_id: str
    review: Review
    finding: str
    reason: str
    operation_event_id: NotRequired[str]
    new_messages: NotRequired[object]
    response: NotRequired[dict[str, object]]
    schema_valid: NotRequired[bool | None]
    confirmed_writes: NotRequired[list[dict[str, str]]]
    matching_versions: NotRequired[dict[int, list[str]]]


def _source_session(workload: dict[str, object], locator: str) -> str:
    """Resolve one original turn to the prepared session through host provenance."""
    sessions = [
        session_id
        for session_id, session in record(workload["sessions"]).items()
        for message in record(record(session)["messages"]).values()
        if record(message)["source_locator"] == locator
    ]
    if len(sessions) != 1:
        raise ValueError(
            "The reviewed source turn must map to one prepared turn"
        )
    return sessions[0]


def _assess(
    reviewed: Review,
    operation: dict[str, object],
    candidates: tuple[str, ...] | None,
    writes: list[dict[str, str]],
    delivery_confirmed: bool,
) -> tuple[str, str, dict[int, list[str]]]:
    """Apply a review decision within the captured evidence's bounds."""
    input_status = record(record(operation["inputs"])["new_messages"])["status"]
    if input_status not in ("available", "truncated"):
        return "inconclusive", "The reviewed input text was not captured.", {}
    if (
        operation["status"] != "returned"
        or record(operation["output"])["status"] != "available"
    ):
        return (
            "inconclusive",
            "The complete extraction response is unavailable.",
            {},
        )
    if reviewed is None:
        return (
            "requires_review",
            "Review the original fact and captured texts.",
            {},
        )
    if candidates is None:
        return (
            "inconclusive",
            "The response has no validated candidate list.",
            {},
        )
    if reviewed == "omitted":
        if not delivery_confirmed:
            return (
                "inconclusive",
                "Extraction delivery for the session is incomplete or unverified.",
                {},
            )
        return (
            "extraction_omission",
            "The reviewed fact is absent from the complete extraction response.",
            {},
        )
    if not reviewed or len(set(reviewed)) != len(reviewed):
        raise ValueError("Select distinct candidate IDs")
    if any(not 0 <= index < len(candidates) for index in reviewed):
        raise ValueError(
            "A reviewed candidate is outside the captured response"
        )
    versions_by_text: dict[str, list[str]] = {}
    for write in writes:
        versions_by_text.setdefault(write["text"], []).append(
            write["version_id"]
        )
    matches = {
        index: versions_by_text.get(candidates[index], []) for index in reviewed
    }
    if not all(matches.values()):
        return (
            "inconclusive",
            "At least one reviewed candidate has no exact confirmed write.",
            matches,
        )
    return (
        "preserved",
        "Confirmed writes preserve all reviewed candidate texts.",
        matches,
    )


def review_extraction(
    trace: dict[str, object],
    journal: dict[str, object],
    source_fact: dict[str, object],
    *,
    reviewed: Review = None,
) -> ExtractionReview:
    """Return one scoped evidence report and, optionally, a reviewed finding.

    Supply the trusted launcher trace, the saved Journal from that same run,
    and a private source locator and fact fixed before execution. Before
    recording an omission or selecting zero-based candidates, verify the
    entire fact and its qualifiers in the captured new messages. The reviewer
    decides whether the candidates together support the fact. This function
    checks the evidence boundary and exact text against the confirmed versions.

    Raises:
        KeyError: A required field is missing.
        ValueError: The inputs disagree, have an invalid shape, or select a
            candidate outside the captured response.
    """
    locator = text(source_fact["source_locator"])
    fact = text(source_fact["fact"])
    if not fact.strip():
        raise ValueError("A reviewed source fact is required")
    workload = record(trace["workload"])
    session_id = _source_session(workload, locator)
    backend = text(trace["backend_source_id"])
    result: ExtractionReview = {
        "source_locator": locator,
        "fact": fact,
        "method": "source_based_manual_review",
        "method_version": 1,
        "journal_through": text(journal["through"]),
        "source_id": backend,
        "review": reviewed,
        "finding": "inconclusive",
        "reason": "The extraction evidence is incomplete.",
    }
    if journal["run"] is None:
        return {
            **result,
            "finding": "inconclusive",
            "reason": "The Journal export has no recorded run to verify.",
        }
    run = record(journal["run"])
    if (
        run["source_id"] != trace["execution_source_id"]
        or run["run_id"] != trace["run_id"]
    ):
        raise ValueError("Trace and Journal must describe the same run")
    observations: list[
        tuple[dict[str, object], dict[str, object], dict[str, object]]
    ] = []
    has_gap = has_capture_gap(journal, backend, session_id)
    for row in map(record, items(journal["events"])):
        if row["source_id"] != backend:
            continue
        event = record(row["observation"])
        payload = record(event["payload"])
        if event["session_id"] == session_id:
            observations.append((row, event, payload))

    operations = [
        (row, event, payload)
        for row, event, payload in observations
        if payload["kind"] == "operation" and payload["name"] == "extract"
    ]
    if (
        len(operations) != 1
        or workload.get("ingest") != "one_native_add_per_session"
    ):
        return {
            **result,
            "finding": "inconclusive",
            "reason": "Expected one observed extraction from a single add in the prepared session.",
        }
    row, event, operation = operations[0]
    exported = record(row.get("content_evidence", {}))
    inputs = record(operation["inputs"])
    operation = {
        **operation,
        "inputs": {
            **inputs,
            "new_messages": exported.get(
                "extraction_new_messages", inputs["new_messages"]
            ),
        },
        "output": exported.get("extraction_response", operation["output"]),
    }
    operation_id = text(event["operation_id"])
    linked = [
        (row, observed, payload)
        for row, observed, payload in observations
        if payload["kind"] == "mutation"
        and payload["change"] == "write"
        and observed.get("operation_id") == operation_id
        and observed.get("run_id") == event.get("run_id")
        and row.get("observed_version_id") is not None
    ]
    if any(payload["text"] is None for _, _, payload in linked):
        return {**result, "reason": "A confirmed write body is unavailable."}
    writes = [
        {
            "event_id": text(observed["event_id"]),
            "version_id": text(row["observed_version_id"]),
            "text": text(payload["text"]),
        }
        for row, observed, payload in linked
    ]
    output = record(operation["output"])
    candidates = (
        extraction_texts(text(output["text"]))
        if output["status"] == "available"
        else None
    )
    finding, reason, matches = _assess(
        reviewed,
        operation,
        candidates,
        writes,
        trace.get("journal_delivery_confirmed") is True and not has_gap,
    )
    return {
        **result,
        "operation_event_id": text(event["event_id"]),
        "new_messages": record(operation["inputs"])["new_messages"],
        "response": output,
        "schema_valid": candidates is not None
        if output["status"] == "available"
        else None,
        "confirmed_writes": writes,
        "matching_versions": matches,
        "finding": finding,
        "reason": reason,
    }


def main() -> None:
    """Print a private report from saved evidence and optional review decisions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, help="Trusted replay trace.")
    parser.add_argument(
        "journal", type=Path, help="Journal export for the replay."
    )
    parser.add_argument(
        "source_fact", type=Path, help="Held source locator and fact."
    )
    review = parser.add_mutually_exclusive_group()
    review.add_argument(
        "--omitted",
        action="store_true",
        help="The complete reply omits the fact present in new messages.",
    )
    review.add_argument(
        "--candidate",
        type=int,
        action="append",
        help="Zero-based candidate supporting the fact. Repeat for additional records.",
    )
    args = parser.parse_args()
    try:
        trace, journal, source_fact = (
            record(json.loads(path.read_text(encoding="utf-8")))
            for path in (args.trace, args.journal, args.source_fact)
        )
        reviewed: Review = tuple(args.candidate) if args.candidate else None
        if args.omitted:
            reviewed = "omitted"
        result = review_extraction(
            trace, journal, source_fact, reviewed=reviewed
        )
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Extraction review failed: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
