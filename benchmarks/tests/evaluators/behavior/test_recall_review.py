"""Check the offline review of an exact write through recall and model context."""

import json

import pytest

from benchmarks.evaluators.behavior.recall_review import review_recall
from benchmarks.inputs.json_fields import items, record


def test_locates_a_recalled_qualifier_absent_from_the_submitted_context() -> (
    None
):
    """The two required versions reach recall, and only the first is sent."""
    trace, journal, source_fact = _replay()

    result = review_recall(trace, journal, source_fact, candidates=(0, 1))

    assert result["finding"] == "not_submitted"
    assert result["candidate_recall_positions"] == {0: [0], 1: [1]}
    assert result["submitted_recall_position"] == 0


def test_verified_slot_carries_the_required_version() -> None:
    """The selected version reaches the serialized request with its provenance."""
    trace, journal, source_fact = _replay()

    result = review_recall(trace, journal, source_fact, candidates=(0,))

    assert result["finding"] == "submitted"
    assert result["submitted_recall_position"] == 0


@pytest.mark.parametrize(
    "request_capture",
    [
        {"status": "not_captured"},
        {"status": "truncated", "text": "partial request"},
        {"status": "available", "text": "different request"},
    ],
)
def test_preserves_the_verified_slot_when_full_request_is_unverified(
    request_capture: dict[str, object],
) -> None:
    """An observed fragment survives without claiming absence from the request."""
    trace, journal, source_fact = _replay()
    context = record(items(record(journal["run"])["contexts"])[0])
    context["request"] = request_capture
    if request_capture["status"] != "available":
        _payload(_entry(journal, "context_use"))["request"] = request_capture

    result = review_recall(trace, journal, source_fact, candidates=(0, 1))

    assert result["finding"] == "inconclusive"
    assert result["submitted_recall_position"] == 0


def test_complete_attached_request_supports_the_review() -> None:
    """The exact observed event can own the request outside its inline field."""
    trace, journal, source_fact = _replay()
    event = _entry(journal, "context_use")
    payload = _payload(event)
    event["content_evidence"] = {"model_request": payload["request"]}
    payload["request"] = {"status": "not_captured"}
    context = record(items(record(journal["run"])["contexts"])[0])
    context["request"] = payload["request"]

    result = review_recall(trace, journal, source_fact, candidates=(0, 1))

    assert result["finding"] == "not_submitted"
    assert result["submitted_recall_position"] == 0


def test_verifies_the_submitted_slot_even_when_extraction_is_unresolved() -> (
    None
):
    """An unresolved source batch does not hide independent recall evidence."""
    trace, journal, source_fact = _replay()
    record(trace["workload"])["ingest"] = "one_native_add_per_date_batch"
    _entry(journal, "retrieval")["recall_versions"] = [None, None]
    context = record(items(record(journal["run"])["contexts"])[0])
    memory = record(items(context["memories"])[0])
    record(items(memory["sources"])[0])["version_id"] = None

    result = review_recall(trace, journal, source_fact, candidates=(0,))

    assert result["finding"] == "inconclusive"
    assert "candidate_recall_positions" not in result
    assert result["unresolved_recall_positions"] == [0, 1]
    assert result["submitted_recall_position"] == 0
    assert result["submitted_version_id"] is None


@pytest.mark.parametrize("kept", [0, 1])
def test_complete_recall_can_establish_a_version_miss(kept: int) -> None:
    """A fully captured return can exclude a reviewed version, even if empty."""
    trace, journal, source_fact = _replay()
    recall = _entry(journal, "retrieval")
    payload = _payload(recall)
    payload["hits"] = items(payload["hits"])[:kept]
    recall["recall_versions"] = items(recall["recall_versions"])[:kept]
    items(journal["events"]).remove(_entry(journal, "context_use"))
    record(journal["run"])["contexts"] = []

    result = review_recall(trace, journal, source_fact, candidates=(1,))

    assert result["finding"] == "not_recalled"
    assert result["candidate_recall_positions"] == {1: []}
    assert "submitted_recall_position" not in result


def test_unresolved_slot_keeps_a_possible_version_miss_inconclusive() -> None:
    """Even identical text cannot stand in for the absent version reference."""
    trace, journal, source_fact = _replay()
    _entry(journal, "retrieval")["recall_versions"] = ["version-0", None]

    result = review_recall(trace, journal, source_fact, candidates=(1,))

    assert result["finding"] == "inconclusive"
    assert result["candidate_recall_positions"] == {1: []}


@pytest.mark.parametrize("candidate", [0, 1])
def test_verifies_a_submitted_recall_slot_with_no_historical_version(
    candidate: int,
) -> None:
    """The exact recall origin remains visible while version identity is unknown."""
    trace, journal, source_fact = _replay()
    _entry(journal, "retrieval")["recall_versions"] = [None, "version-1"]
    context = record(items(record(journal["run"])["contexts"])[0])
    memory = record(items(context["memories"])[0])
    record(items(memory["sources"])[0])["version_id"] = None

    result = review_recall(trace, journal, source_fact, candidates=(candidate,))

    assert result["finding"] == "inconclusive"
    assert result["candidate_recall_positions"] == {
        candidate: ([] if candidate == 0 else [1])
    }
    assert result["unresolved_recall_positions"] == [0]
    assert result["submitted_recall_position"] == 0
    assert result["submitted_version_id"] is None


def test_conflicting_historical_version_does_not_establish_a_submitted_slot() -> (
    None
):
    """A mismatched invocation projection cannot establish a slot's origin."""
    trace, journal, source_fact = _replay()
    context = record(items(record(journal["run"])["contexts"])[0])
    memory = record(items(context["memories"])[0])
    record(items(memory["sources"])[0])["version_id"] = "version-1"

    result = review_recall(trace, journal, source_fact, candidates=(0,))

    assert result["finding"] == "inconclusive"
    assert "submitted_recall_position" not in result


def test_preserves_duplicate_slots_in_their_original_positions() -> None:
    """Repeated native return slots identify the same version independently."""
    trace, journal, source_fact = _replay()
    recall = _entry(journal, "retrieval")
    hits = items(_payload(recall)["hits"])
    hits.append(hits[1])
    items(recall["recall_versions"]).append("version-1")

    result = review_recall(trace, journal, source_fact, candidates=(1,))

    assert result["finding"] == "not_submitted"
    assert result["candidate_recall_positions"] == {1: [1, 2]}


@pytest.mark.parametrize("session", [None, "task-session"])
@pytest.mark.parametrize("matched_fragment", [True, False])
def test_a_relevant_capture_gap_keeps_the_finding_inconclusive(
    session: str | None,
    matched_fragment: bool,
) -> None:
    """A gap leaves only the independently verified submitted slot usable."""
    trace, journal, source_fact = _replay()
    coverage = record(record(journal["capture_coverage"])["execution"])
    items(coverage["gaps"]).append(
        {
            "position": "4",
            "report": {"reason": "capture_failed", "session_id": session},
        }
    )
    if not matched_fragment:
        record(items(trace["model_requests"])[0])["memory_context"] = (
            "Different"
        )

    result = review_recall(trace, journal, source_fact, candidates=(0, 1))

    assert result["finding"] == "inconclusive"
    assert result["reason"] == "An applicable capture gap limits this run."
    assert "candidate_recall_positions" not in result
    if matched_fragment:
        assert result["submitted_recall_position"] == 0
        assert result["submitted_version_id"] == "version-0"
    else:
        assert "submitted_recall_position" not in result


def test_delivery_uncertainty_reconciles_with_the_exact_captured_slot() -> None:
    """Only a retained observation in the reported producer stream resolves uncertainty."""
    trace, journal, source_fact = _replay()
    coverage = record(record(journal["capture_coverage"])["execution"])
    stream = {"producer_id": "producer", "producer_epoch": "epoch"}
    items(coverage["gaps"]).append(
        {
            "position": "4",
            "report": {
                **stream,
                "first_sequence": "4",
                "last_sequence": "4",
                "reason": "acknowledgement_unconfirmed",
            },
        }
    )
    assert (
        review_recall(trace, journal, source_fact, candidates=(0,))["finding"]
        == "inconclusive"
    )

    context = record(_entry(journal, "context_use")["observation"])
    context.update(stream, sequence="4")
    assert (
        review_recall(trace, journal, source_fact, candidates=(0,))["finding"]
        == "submitted"
    )
    coverage["truncated"] = True
    assert (
        review_recall(trace, journal, source_fact, candidates=(0,))["finding"]
        == "inconclusive"
    )


def test_does_not_use_a_recall_from_another_run() -> None:
    """A recall and its hits must belong to the current run and session."""
    trace, journal, source_fact = _replay()
    record(_entry(journal, "retrieval")["observation"])["run_id"] = "other-run"

    result = review_recall(trace, journal, source_fact, candidates=(0, 1))

    assert result["finding"] == "inconclusive"
    assert "candidate_recall_positions" not in result


def test_incomplete_slot_list_does_not_establish_a_recall_miss() -> None:
    """The stored references must account for every returned slot."""
    trace, journal, source_fact = _replay()
    _entry(journal, "retrieval")["recall_versions"] = ["version-0"]

    result = review_recall(trace, journal, source_fact, candidates=(1,))

    assert result["finding"] == "inconclusive"
    assert "candidate_recall_positions" not in result


def test_equal_request_text_without_the_context_origin_is_inconclusive() -> (
    None
):
    """Matching text without an explicit origin cannot determine the used version."""
    trace, journal, source_fact = _replay()
    memory = record(
        items(_payload(_entry(journal, "context_use"))["memories"])[0]
    )
    memory["sources"] = []

    result = review_recall(trace, journal, source_fact, candidates=(0, 1))

    assert result["finding"] == "inconclusive"
    assert result["candidate_recall_positions"] == {0: [0], 1: [1]}
    assert "submitted_recall_position" not in result


def test_fragment_different_from_the_serialized_request_is_inconclusive() -> (
    None
):
    """An SDK observation alone cannot establish what was sent."""
    trace, journal, source_fact = _replay()
    record(items(trace["model_requests"])[0])["memory_context"] = "Different"

    result = review_recall(trace, journal, source_fact, candidates=(0,))

    assert result["finding"] == "inconclusive"
    assert "submitted_recall_position" not in result


def test_no_negative_context_finding_when_a_second_request_exists() -> None:
    """The first captured request cannot establish absence from later calls."""
    trace, journal, source_fact = _replay()
    items(trace["model_requests"]).append(
        {"memory_context": "Another fragment"}
    )

    result = review_recall(trace, journal, source_fact, candidates=(0, 1))

    assert result["finding"] == "inconclusive"
    assert "submitted_recall_position" not in result


def _entry(journal: dict[str, object], kind: str) -> dict[str, object]:
    """Find a fixture row by its public observation kind."""
    return next(
        row
        for row in map(record, items(journal["events"]))
        if _payload(row)["kind"] == kind
    )


def _payload(row: dict[str, object]) -> dict[str, object]:
    """Read the materialized payload from a fixture row."""
    return record(record(row["observation"])["payload"])


def _event(
    source: str,
    event_id: str,
    session: str | None,
    payload: dict[str, object],
    *,
    operation_id: str | None = None,
    run_id: str | None = None,
    **fields: object,
) -> dict[str, object]:
    """Make one exported Journal row at a specified source and session."""
    return {
        "source_id": source,
        "observation": {
            "event_id": event_id,
            "session_id": session,
            "run_id": run_id,
            "payload": payload,
            "operation_id": operation_id,
        },
        **fields,
    }


def _replay() -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    """Use unique scoped writes and one request that selects the first hit."""
    first = "The blue notebook is in the east locker."
    qualifier = "Use the east locker only while the west locker is wet."
    fact = f"{first} {qualifier}"
    locator = "question/haystack_sessions/0/2"
    trace: dict[str, object] = {
        "backend_source_id": "backend",
        "execution_source_id": "execution",
        "run_id": "run",
        "session_id": "task-session",
        "retrieval_event_id": "recall",
        "journal_delivery_confirmed": True,
        "runtime": {"tools": []},
        "backend_profile": {"observations": ["extract", "write", "recall"]},
        "model_requests": [
            {
                "memory_context": first,
                "context_event_id": "context",
                "tool_results": [],
            }
        ],
        "workload": {
            "ingest": "one_native_add_per_session",
            "sessions": {
                "history-session": {
                    "messages": {"turn": {"source_locator": locator}}
                }
            },
        },
    }
    extraction = _event(
        "backend",
        "extraction",
        "history-session",
        {
            "kind": "operation",
            "name": "extract",
            "status": "returned",
            "inputs": {"new_messages": {"status": "available", "text": fact}},
            "output": {
                "status": "available",
                "text": json.dumps(
                    {
                        "memory": [
                            {
                                "id": str(index),
                                "text": body,
                                "attributed_to": "user",
                            }
                            for index, body in enumerate((first, qualifier))
                        ]
                    }
                ),
            },
        },
        operation_id="add",
    )
    writes = [
        _event(
            "backend",
            f"write-{index}",
            "history-session",
            {
                "kind": "mutation",
                "change": "write",
                "native_id": f"native-{index}",
                "text": body,
            },
            operation_id="add",
            observed_version_id=f"version-{index}",
        )
        for index, body in enumerate((first, qualifier))
    ]
    recall = _event(
        "backend",
        "recall",
        "task-session",
        {
            "kind": "retrieval",
            "hits": [
                {"native_id": "native-0", "text": first},
                {"native_id": "native-1", "text": qualifier},
            ],
        },
        run_id="run",
        recall_versions=["version-0", "version-1"],
    )
    slot = {"source_id": "backend", "event_id": "recall", "position": 0}
    request = {
        "status": "available",
        "text": json.dumps({"messages": [{"role": "user", "content": first}]}),
    }
    context = _event(
        "execution",
        "context",
        "task-session",
        {
            "kind": "context_use",
            "invocation_id": "invocation",
            "request": request,
            "memories": [
                {
                    "injected": {"status": "available", "text": first},
                    "sources": [{**slot, "native_id": "native-0"}],
                }
            ],
        },
        run_id="run",
    )
    journal: dict[str, object] = {
        "through": "5",
        "capture_coverage": {
            source: {
                "source_id": source,
                "through": "5",
                "status": "unknown",
                "gaps": [],
                "truncated": False,
            }
            for source in ("backend", "execution")
        },
        "run": {
            "source_id": "execution",
            "run_id": "run",
            "session_id": "task-session",
            "contexts": [
                {
                    "event_id": "context",
                    "invocation_id": "invocation",
                    "request": request,
                    "memories": [
                        {
                            "injected": {"status": "available", "text": first},
                            "sources": [{**slot, "version_id": "version-0"}],
                        }
                    ],
                }
            ],
            "contexts_truncated": False,
        },
        "events": [context, recall, *writes, extraction],
    }
    return trace, journal, {"source_locator": locator, "fact": fact}
