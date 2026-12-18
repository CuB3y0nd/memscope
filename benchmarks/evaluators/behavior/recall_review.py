"""Trace native recall slots and reviewed versions in a saved reference replay."""

import argparse
import json
from pathlib import Path

from benchmarks.evaluators.coverage import has_capture_gap
from benchmarks.evaluators.fidelity.extraction_review import review_extraction
from benchmarks.inputs.json_fields import items, record, text


def _events(
    journal: dict[str, object], trace: dict[str, object]
) -> tuple[bool, list[dict[str, object]], list[dict[str, object]]]:
    """Find run-scoped observations and gaps affecting either source."""
    backend = text(trace["backend_source_id"])
    execution = text(trace["execution_source_id"])
    session = text(trace["session_id"])
    run = text(trace["run_id"])
    gap = any(
        has_capture_gap(journal, source, session, run=run)
        for source in (backend, execution)
    )
    recalls: list[dict[str, object]] = []
    contexts: list[dict[str, object]] = []
    for row in map(record, items(journal["events"])):
        source = row["source_id"]
        if source not in (backend, execution):
            continue
        event = record(row["observation"])
        payload = record(event["payload"])
        kind = payload["kind"]
        if event["session_id"] != session or event.get("run_id") != run:
            continue
        if source == backend and kind == "retrieval":
            recalls.append(row)
        if source == execution and kind == "context_use":
            contexts.append(row)
    return gap, recalls, contexts


def _has_complete_request(
    context: dict[str, object], event_row: dict[str, object]
) -> bool:
    """Check the actual request's inline or same-event attachment capture."""
    payload = record(record(event_row["observation"])["payload"])
    request = payload.get("request")
    if not isinstance(request, dict) or request != context.get("request"):
        return False
    if request.get("status") == "not_captured":
        request = record(event_row.get("content_evidence", {})).get(
            "model_request"
        )
    return (
        isinstance(request, dict)
        and request.get("status") == "available"
        and isinstance(body := request.get("text"), str)
        and bool(body.strip())
    )


def _submitted_position(
    requests: object,
    context: dict[str, object],
    context_event: dict[str, object],
    recall: dict[str, object],
) -> int | None:
    """Verify one client request, captured fragment, and resolved recall origin.

    The projected context and immutable event must agree. A matching string
    alone establishes no provenance. A verified slot can have an unresolved
    historical version. Return None when the single-fragment request lacks a
    verified origin.
    """
    if not isinstance(requests, list) or len(requests) != 1:
        return None
    request = record(requests[0])
    payload = record(context_event["payload"])
    invocation = payload.get("invocation_id")
    memories = items(context["memories"])
    recorded_memories = items(payload["memories"])
    if len(memories) != 1 or len(recorded_memories) != 1:
        return None
    memory = record(memories[0])
    recorded_memory = record(recorded_memories[0])
    injected = record(memory["injected"])
    fragment = injected.get("text")
    verified_sources = items(memory["sources"])
    claims = items(recorded_memory["sources"])
    if len(verified_sources) != 1 or len(claims) != 1:
        return None
    verified, claimed = verified_sources[0], claims[0]
    if (
        injected["status"] != "available"
        or not isinstance(fragment, str)
        or not fragment
        or injected != recorded_memory["injected"]
        or request.get("memory_context") != fragment
        or request.get("tool_results") != []
        or request.get("context_event_id") != context_event["event_id"]
        or context["event_id"] != context_event["event_id"]
        or not isinstance(invocation, str)
        or not invocation
        or context.get("invocation_id") != invocation
        or not isinstance(verified, dict)
        or not isinstance(claimed, dict)
    ):
        return None

    observation = record(recall["observation"])
    versions = items(recall["recall_versions"])
    position = verified.get("position")
    if type(position) is not int or not 0 <= position < len(versions):
        return None
    version = versions[position]
    if (
        (version is not None and not isinstance(version, str))
        or "version_id" not in verified
        or verified["version_id"] != version
    ):
        return None
    hit = record(items(record(observation["payload"])["hits"])[position])
    expected = {
        "source_id": recall["source_id"],
        "event_id": observation["event_id"],
        "position": position,
    }
    if (
        any(
            verified.get(key) != value or claimed.get(key) != value
            for key, value in expected.items()
        )
        or claimed.get("native_id") != hit["native_id"]
        or hit["text"] != fragment
    ):
        return None
    return position


def review_recall(
    trace: dict[str, object],
    journal: dict[str, object],
    source_fact: dict[str, object],
    *,
    candidates: tuple[int, ...],
) -> dict[str, object]:
    """Follow the exact candidate versions from extraction to a model request.

    Supply the same replay export and held source fact used for extraction
    review. Candidate IDs identify the records that jointly support the fact.
    The report keeps the observed slot and any historical version distinct,
    even when extraction review cannot identify the candidate versions. It
    applies to a direct reference replay with one native retrieval and one
    submitted memory fragment. Report delivery gaps with any verified slot
    and leave the run-level finding inconclusive. An absence claim also
    requires a complete captured request. The review follows exact memory
    versions and does not establish task necessity or general context
    sufficiency. Pre-task eligibility requires separate evidence.

    Raises:
        KeyError: A required field is missing from the export or source fact.
        ValueError: The inputs disagree or a candidate ID is invalid.
    """
    extraction = review_extraction(
        trace, journal, source_fact, reviewed=candidates
    )
    output: dict[str, object] = {
        "fact": extraction["fact"],
        "source_locator": extraction["source_locator"],
        "journal_through": extraction["journal_through"],
        "finding": "inconclusive",
    }
    if extraction["finding"] == "preserved":
        output["candidate_versions"] = extraction["matching_versions"]
    profile = trace.get("backend_profile")
    if journal["run"] is None:
        return {**output, "reason": extraction["reason"]}
    run = record(journal["run"])
    if (
        record(trace["runtime"]).get("tools") != []
        or profile is None
        or "recall" not in items(record(profile).get("observations", []))
        or run["session_id"] != trace["session_id"]
    ):
        return {**output, "reason": "A qualified tool-free replay is required."}
    gap, recalls, contexts = _events(journal, trace)
    if len(recalls) != 1:
        return {
            **output,
            "reason": "Expected one recall for the run and session.",
        }
    recall = recalls[0]
    observation = record(recall["observation"])
    hits = items(record(observation["payload"])["hits"])
    versions = items(recall["recall_versions"])
    if observation["event_id"] != trace["retrieval_event_id"] or len(
        hits
    ) != len(versions):
        return {
            **output,
            "reason": "The recorded recall could not be verified.",
        }

    unresolved_positions = [
        index
        for index, version in enumerate(versions)
        if not isinstance(version, str)
    ]
    output.update(
        recall_event_id=observation["event_id"],
        backend_source_id=recall["source_id"],
        unresolved_recall_positions=unresolved_positions,
    )
    observed_contexts = items(run["contexts"])
    context = (
        record(observed_contexts[0])
        if len(observed_contexts) == 1 and not run["contexts_truncated"]
        else None
    )
    submitted = (
        _submitted_position(
            trace.get("model_requests"),
            context,
            record(contexts[0]["observation"]),
            recall,
        )
        if context is not None and len(contexts) == 1
        else None
    )
    if context is not None and submitted is not None:
        output.update(
            context_event_id=context["event_id"],
            execution_source_id=trace["execution_source_id"],
            submitted_recall_position=submitted,
            submitted_version_id=versions[submitted],
        )
    if gap:
        return {
            **output,
            "reason": "An applicable capture gap limits this run.",
        }
    if trace.get("journal_delivery_confirmed") is not True:
        return {
            **output,
            "reason": "Capture delivery for this run is unverified.",
        }
    if extraction["finding"] != "preserved":
        return {**output, "reason": extraction["reason"]}

    matches = extraction["matching_versions"]
    positions = {
        candidate: [
            position
            for position, version in enumerate(versions)
            if isinstance(version, str) and version in expected
        ]
        for candidate, expected in matches.items()
    }
    output["candidate_recall_positions"] = positions
    if not all(positions.values()):
        if unresolved_positions:
            return {
                **output,
                "reason": "Unresolved recall slots leave version presence uncertain.",
            }
        return {
            **output,
            "finding": "not_recalled",
            "reason": "At least one reviewed candidate has no version in the recorded recall.",
        }
    if submitted is None:
        return {
            **output,
            "reason": "The submitted fragment or its recall origin is unverified.",
        }
    if not isinstance(versions[submitted], str):
        return {
            **output,
            "reason": "The submitted slot's version is unresolved.",
        }
    if all(submitted in slots for slots in positions.values()):
        return {**output, "finding": "submitted"}
    if context is None or not _has_complete_request(context, contexts[0]):
        return {
            **output,
            "reason": "The complete recorded model request is unverified.",
        }
    return {**output, "finding": "not_submitted"}


def main() -> None:
    """Print a private recall review from the saved evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, help="Trusted replay trace.")
    parser.add_argument(
        "journal", type=Path, help="Journal export for the replay."
    )
    parser.add_argument(
        "source_fact", type=Path, help="Held source locator and fact."
    )
    parser.add_argument(
        "--candidate",
        type=int,
        action="append",
        required=True,
        help="Reviewed zero-based candidate ID. Repeat for additional records.",
    )
    args = parser.parse_args()
    try:
        trace, journal, source_fact = (
            record(json.loads(path.read_text(encoding="utf-8")))
            for path in (args.trace, args.journal, args.source_fact)
        )
        result = review_recall(
            trace, journal, source_fact, candidates=tuple(args.candidate)
        )
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Recall review failed: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
