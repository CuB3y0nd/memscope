"""Verify the independent semantic review's evidence and witness boundaries."""

import pytest

from benchmarks.evaluators.semantic.projection import project_recall
from benchmarks.evaluators.semantic.review import check_witnesses
from benchmarks.inputs.json_fields import items, record


def test_semantic_witnesses_preserve_original_slot_indices() -> None:
    """A validated model answer identifies only actual supplied evidence."""
    assert check_witnesses(
        {"verdict": "supported", "witnesses": [2, 0]}, 3
    ) == ("supported", [2, 0])


@pytest.mark.parametrize("witnesses", [[True], [-1], [1], [0, 0], []])
def test_provider_cannot_create_evidence_references(
    witnesses: list[object],
) -> None:
    """Reject fabricated and boolean positions and support without a witness."""
    with pytest.raises(ValueError, match="witness"):
        check_witnesses({"verdict": "supported", "witnesses": witnesses}, 1)


def _observed_run() -> tuple[dict[str, object], dict[str, object]]:
    """Create a small public evidence control with an unrelated native write."""
    hit = {"native_id": "a", "text": "She works in London."}
    fragment = {"injected": {"status": "available", "text": hit["text"]}}

    def row(
        position: str,
        source: str,
        event: str,
        payload: dict[str, object],
        session: str = "task_session",
    ) -> dict[str, object]:
        return {
            "source_id": source,
            "position": position,
            "observed_version_id": "version"
            if payload["kind"] == "mutation"
            else None,
            "observation": {
                "event_id": event,
                "operation_id": "search",
                "run_id": "run",
                "session_id": session,
                "payload": payload,
            },
        }

    trace: dict[str, object] = {
        "backend_source_id": "backend",
        "execution_source_id": "execution",
        "session_id": "task_session",
        "run_id": "run",
        "retrieval_event_id": "recall",
        "backend_profile": {"adapter": "mem0", "observations": ["recall"]},
        "journal_delivery_confirmed": True,
        "workload": {"sessions": {"approved_history": {}}},
    }
    journal: dict[str, object] = {
        "through": "7",
        "capture_coverage": {
            "backend": {
                "source_id": "backend",
                "through": "7",
                "truncated": False,
                "gaps": [],
            }
        },
        "run": {
            "source_id": "execution",
            "run_id": "run",
            "session_id": "task_session",
            "coverage": {"through": "7"},
            "contexts_truncated": False,
            "contexts": [
                {
                    "event_id": "context",
                    "invocation_id": "provider",
                    "mapping_coverage": "partial",
                    "memories": [fragment],
                }
            ],
            "recalls": {
                "truncated": False,
                "searches": [
                    {
                        "source_id": "backend",
                        "event_id": "recall",
                        "hits": [dict(hit)],
                    }
                ],
            },
        },
        "events": [
            row(
                "3",
                "backend",
                "allowed-write",
                {
                    "kind": "mutation",
                    "change": "write",
                    "text": "She heads finance.",
                },
                "approved_history",
            ),
            row(
                "4",
                "backend",
                "unrelated-write",
                {
                    "kind": "mutation",
                    "change": "write",
                    "text": "Unrelated private text.",
                },
                "other_history",
            ),
            row("5", "backend", "recall", {"kind": "retrieval", "hits": [hit]}),
            row(
                "6",
                "execution",
                "context",
                {
                    "kind": "context_use",
                    "mapping_coverage": "partial",
                    "invocation_id": "provider",
                    "memories": [fragment],
                },
            ),
        ],
    }
    return trace, journal


def test_projection_keeps_actual_slots_and_excludes_other_history() -> None:
    """Prior writes, complete native recall and partial model memory stay distinct."""
    observed = project_recall(*_observed_run())
    writes, recall, context = (
        observed.writes,
        observed.recall,
        observed.model_memory,
    )
    assert [slot.event_id for slot in writes.slots] == ["allowed-write"]
    assert not writes.complete and recall.complete and not context.complete
    assert [slot.event_id for slot in recall.slots] == ["recall"]
    assert [slot.event_id for slot in context.slots] == ["context"]


def test_supplied_run_cannot_substitute_another_source() -> None:
    """A supplied trace alone cannot authorize evidence from a different run."""
    trace, journal = _observed_run()
    trace["execution_source_id"] = "another_source"
    with pytest.raises(ValueError, match="same run"):
        project_recall(trace, journal)


def test_incomplete_delivery_prevents_complete_context_claim() -> None:
    """One fragment and an apparent complete mapping cannot replace delivery."""
    trace, journal = _observed_run()
    trace["journal_delivery_confirmed"] = False
    run = record(journal["run"])
    record(items(run["contexts"])[0])["mapping_coverage"] = "complete"
    row = record(items(journal["events"])[-1])
    record(record(row["observation"])["payload"])["mapping_coverage"] = (
        "complete"
    )
    trace["model_requests"] = [{"context_event_id": "context"}]
    assert not project_recall(trace, journal).model_memory.complete


def test_mapping_disagreement_denies_the_context_projection() -> None:
    """A summary cannot upgrade the immutable event's coverage."""
    trace, journal = _observed_run()
    run = record(journal["run"])
    record(items(run["contexts"])[0])["mapping_coverage"] = "complete"
    with pytest.raises(ValueError, match="mapping differs"):
        project_recall(trace, journal)
