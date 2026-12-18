"""Exercise independent extraction review against the exported Journal contract."""

import json

import pytest

from benchmarks.evaluators.fidelity.extraction_review import review_extraction
from benchmarks.inputs.json_fields import items, record


def test_attributes_a_reviewed_omission_to_the_complete_extraction() -> None:
    """A confirmed input and complete reply can establish where a fact was lost."""
    trace, journal, source_fact = _evidence()

    result = review_extraction(trace, journal, source_fact, reviewed="omitted")

    assert result["finding"] == "extraction_omission"
    assert result["schema_valid"] is True
    assert result["operation_event_id"] == "extraction-event"


def test_links_a_reviewed_candidate_to_its_confirmed_version() -> None:
    """The source fact is preserved when the exact chosen candidate was written."""
    trace, journal, source_fact = _evidence(
        candidate_text="The blue notebook belongs in the east locker."
    )

    assert (
        review_extraction(trace, journal, source_fact)["finding"]
        == "requires_review"
    )
    result = review_extraction(trace, journal, source_fact, reviewed=(0,))
    assert result["finding"] == "preserved"
    assert result["matching_versions"] == {0: ["version"]}


def test_unavailable_body_cannot_prove_a_memory_fault() -> None:
    """Keep evidence unavailable rather than scoring the missing write."""
    trace, journal, source_fact = _evidence(candidate_text="The original value")
    row = record(items(journal["events"])[-1])
    record(record(row["observation"])["payload"])["text"] = None
    result = review_extraction(trace, journal, source_fact, reviewed=(0,))
    assert result["finding"] == "inconclusive"
    assert "unavailable" in result["reason"]


def test_every_candidate_supporting_one_fact_needs_its_own_write() -> None:
    """A fact can depend on separate records for the value and its qualifier."""
    trace, journal, source_fact = _evidence(
        candidate_text="The blue notebook belongs in the east locker.",
        additional_candidate="Use the east locker only while the west locker is wet.",
    )

    result = review_extraction(trace, journal, source_fact, reviewed=(0, 1))
    assert result["finding"] == "inconclusive"
    assert result["matching_versions"] == {0: ["version"], 1: []}
    items(journal["events"]).append(
        {
            "source_id": "backend",
            "observed_version_id": "qualifier-version",
            "observation": {
                "event_id": "qualifier-write",
                "session_id": "opaque-session",
                "operation_id": "native-operation",
                "payload": {
                    "kind": "mutation",
                    "change": "write",
                    "text": "Use the east locker only while the west locker is wet.",
                },
            },
        }
    )

    result = review_extraction(trace, journal, source_fact, reviewed=(0, 1))
    assert result["finding"] == "preserved"
    assert result["matching_versions"] == {
        0: ["version"],
        1: ["qualifier-version"],
    }


@pytest.mark.parametrize(
    "output_status", ["truncated", "not_captured", "unavailable"]
)
def test_incomplete_reply_cannot_establish_omission(output_status: str) -> None:
    """An incomplete capture can hide supporting evidence."""
    trace, journal, source_fact = _evidence(output_status=output_status)

    result = review_extraction(trace, journal, source_fact, reviewed="omitted")
    assert result["finding"] == "inconclusive"
    assert result["schema_valid"] is None
    assert (
        review_extraction(trace, journal, source_fact)["finding"]
        == "inconclusive"
    )


def test_capture_gap_keeps_omission_inconclusive() -> None:
    """A source-wide gap could hide another reply from the selected session."""
    trace, journal, source_fact = _evidence()
    coverage = record(record(journal["capture_coverage"])["backend"])
    items(coverage["gaps"]).append(
        {"position": "2", "report": {"reason": "queue_full"}}
    )

    result = review_extraction(trace, journal, source_fact, reviewed="omitted")
    assert result["finding"] == "inconclusive"


@pytest.mark.parametrize("response", ['{"memory": [', '{"results": []}'])
def test_invalid_extraction_cannot_establish_omission(response: str) -> None:
    """Invalid output cannot establish the semantic absence of a source fact."""
    trace, journal, source_fact = _evidence()
    event = record(record(items(journal["events"])[0])["observation"])
    record(record(event["payload"])["output"])["text"] = response

    result = review_extraction(trace, journal, source_fact, reviewed="omitted")

    assert result["schema_valid"] is False
    assert result["finding"] == "inconclusive"
    assert "no validated candidate list" in result["reason"]


@pytest.mark.parametrize(
    "operation, session, stored",
    [
        ("other-operation", "opaque-session", "Full reviewed fact"),
        ("native-operation", "other-session", "Full reviewed fact"),
        ("native-operation", "opaque-session", "Fact without its qualifier"),
    ],
)
def test_unlinked_or_different_write_does_not_confirm_preservation(
    operation: str, session: str, stored: str
) -> None:
    """A candidate without a matching write leaves persistence uncertain."""
    trace, journal, source_fact = _evidence(
        candidate_text="Full reviewed fact",
        write_operation=operation,
        write_session=session,
        written_text=stored,
    )

    result = review_extraction(trace, journal, source_fact, reviewed=(0,))
    assert result["finding"] == "inconclusive"
    assert result["matching_versions"] == {0: []}


def test_rejects_a_journal_from_another_run() -> None:
    """An evaluator must bind the source review to the exact replay export."""
    trace, journal, source_fact = _evidence()
    record(journal["run"])["run_id"] = "other-run"

    with pytest.raises(ValueError, match="same run"):
        review_extraction(trace, journal, source_fact)


def test_missing_run_cannot_bind_the_export() -> None:
    """The report stops when it cannot verify the replay's identity."""
    trace, journal, source_fact = _evidence()
    journal["run"] = None

    result = review_extraction(trace, journal, source_fact, reviewed="omitted")
    assert result["finding"] == "inconclusive"
    assert "operation_event_id" not in result


def test_rejects_a_turn_from_outside_the_prepared_history() -> None:
    """The source fact must come from a turn the Target received."""
    trace, journal, source_fact = _evidence()
    source_fact["source_locator"] = "question/haystack_sessions/1/0"

    with pytest.raises(ValueError, match="one prepared turn"):
        review_extraction(trace, journal, source_fact)


def test_rejects_a_candidate_outside_the_captured_response() -> None:
    """A mistaken index must not read past the model's actual result."""
    trace, journal, source_fact = _evidence()

    with pytest.raises(ValueError, match="outside the captured response"):
        review_extraction(trace, journal, source_fact, reviewed=(1,))


def _evidence(
    *,
    candidate_text: str = "The green notebook belongs in the west locker.",
    additional_candidate: str | None = None,
    output_status: str = "available",
    write_operation: str = "native-operation",
    write_session: str = "opaque-session",
    written_text: str | None = None,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    """Provide one original turn, one extraction, and independently linked writes."""
    fact = "The blue notebook belongs in the east locker."
    locator = "question/haystack_sessions/0/2"
    candidates = [candidate_text]
    if additional_candidate is not None:
        candidates.append(additional_candidate)
    trace: dict[str, object] = {
        "backend_source_id": "backend",
        "execution_source_id": "execution",
        "run_id": "run",
        "journal_delivery_confirmed": True,
        "workload": {
            "ingest": "one_native_add_per_session",
            "sessions": {
                "opaque-session": {
                    "messages": {"turn": {"source_locator": locator}},
                }
            },
        },
    }
    journal: dict[str, object] = {
        "through": "3",
        "capture_coverage": {
            "backend": {
                "source_id": "backend",
                "through": "3",
                "status": "unknown",
                "gaps": [],
                "truncated": False,
            }
        },
        "run": {"source_id": "execution", "run_id": "run"},
        "events": [
            {
                "source_id": "backend",
                "observation": {
                    "event_id": "extraction-event",
                    "session_id": "opaque-session",
                    "operation_id": "native-operation",
                    "payload": {
                        "kind": "operation",
                        "name": "extract",
                        "status": "returned",
                        "inputs": {
                            "new_messages": {
                                "status": "available",
                                "text": fact,
                            }
                        },
                        "output": {
                            "status": output_status,
                            "text": json.dumps(
                                {
                                    "memory": [
                                        {
                                            "id": str(index),
                                            "text": value,
                                            "attributed_to": "user",
                                        }
                                        for index, value in enumerate(
                                            candidates
                                        )
                                    ]
                                }
                            ),
                        },
                    },
                },
            },
            {
                "source_id": "backend",
                "observed_version_id": "version",
                "observation": {
                    "event_id": "write-event",
                    "session_id": write_session,
                    "operation_id": write_operation,
                    "payload": {
                        "kind": "mutation",
                        "change": "write",
                        "text": candidate_text
                        if written_text is None
                        else written_text,
                    },
                },
            },
        ],
    }
    return trace, journal, {"source_locator": locator, "fact": fact}
