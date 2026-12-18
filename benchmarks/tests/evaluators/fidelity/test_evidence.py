"""Exercise evidence validation independently of grouping or evaluator calls."""

import pytest

from benchmarks.evaluators.fidelity.evidence import verify_source_checks
from benchmarks.inputs.json_fields import items, record


def _evidence(
    *, attached: bool = True
) -> tuple[dict[str, object], dict[str, object]]:
    """Return one write and its exact recorded extraction with reordered delivery."""
    call = {
        "operation_id": "add-one",
        "producer_id": "collector",
        "producer_epoch": "first",
        "session_id": "session",
        "run_id": "run",
    }
    captured = {"status": "available", "text": "Complete recorded request"}
    source = {
        "source_id": "backend",
        "position": "2",
        "observation": {
            **call,
            "event_id": "source",
            "sequence": "1",
            "payload": {
                "kind": "operation",
                "name": "extract",
                "status": "returned",
                "inputs": {
                    "request": {"status": "not_captured"}
                    if attached
                    else captured
                },
            },
        },
        "content_evidence": {"model_request": captured} if attached else {},
    }
    subject = {"source_id": "backend", "event_id": "write"}
    write = {
        "source_id": subject["source_id"],
        "position": "1",
        "observation": {
            **call,
            "event_id": subject["event_id"],
            "sequence": "2",
            "payload": {
                "kind": "mutation",
                "change": "write",
                "text": "This felt familiar.",
                "extraction_event_id": "source",
            },
        },
    }
    journal: dict[str, object] = {"through": "2", "events": [source, write]}
    check: dict[str, object] = {
        "status": "pending",
        "subject": subject,
        "position": "1",
        "extraction_event_id": "source",
        "check": {
            "subject": subject,
            "data": None,
            "through": "2",
            "requests": [
                {
                    "kind": "entails",
                    "claim": "This felt familiar.",
                    "premises": ["New Messages:\nuser: déjà vu"],
                }
            ],
        },
    }
    return journal, check


@pytest.mark.parametrize("attached", [False, True])
def test_matching_request_uses_source_local_producer_order(
    attached: bool,
) -> None:
    """Late delivery can preserve the exact source and ordered premise slots."""
    journal, check = _evidence(attached=attached)
    verify_source_checks(journal, [check])


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("operation_id", "another-add"),
        ("producer_epoch", "another-epoch"),
        ("session_id", "another-session"),
        ("run_id", "another-run"),
        ("sequence", "3"),
    ],
)
def test_matching_text_does_not_override_conflicting_call_evidence(
    field: str, value: str
) -> None:
    """Identical text on a different call cannot justify sharing."""
    journal, check = _evidence()
    source, _ = map(record, items(journal["events"]))
    record(source["observation"])[field] = value
    with pytest.raises(ValueError, match="does not match its native call"):
        verify_source_checks(journal, [check])


def test_extraction_must_be_visible_at_check_boundary() -> None:
    """A later Journal export cannot retroactively supply check evidence."""
    journal, check = _evidence()
    record(check["check"])["through"] = "1"
    with pytest.raises(ValueError, match="does not match its native call"):
        verify_source_checks(journal, [check])


def test_source_event_id_must_match_the_committed_write() -> None:
    """A pending check cannot choose the extraction used for byte sharing."""
    journal, check = _evidence()
    check["extraction_event_id"] = "unrelated"
    with pytest.raises(ValueError, match="does not match its committed write"):
        verify_source_checks(journal, [check])


def test_extraction_identity_is_local_to_the_registered_source() -> None:
    """An identical source event ID under another grant cannot resolve a write."""
    journal, check = _evidence()
    source, _ = map(record, items(journal["events"]))
    source["source_id"] = "a-different-backend"
    with pytest.raises(
        ValueError, match="extraction is missing from the Journal"
    ):
        verify_source_checks(journal, [check])


def test_missing_request_does_not_count_as_reusable_source() -> None:
    """An incomplete attached capture cannot qualify a pending check."""
    journal, check = _evidence()
    source, _ = map(record, items(journal["events"]))
    record(source["content_evidence"])["model_request"] = {
        "status": "truncated"
    }
    with pytest.raises(ValueError, match="unavailable or incomplete"):
        verify_source_checks(journal, [check])


def test_pending_claim_must_match_the_committed_text() -> None:
    """A correctly linked write can only establish the original check claim."""
    journal, check = _evidence()
    [request] = map(record, items(record(check["check"])["requests"]))
    request["claim"] = "This never felt familiar."
    with pytest.raises(ValueError, match="does not match its committed text"):
        verify_source_checks(journal, [check])


def test_evaluated_check_keeps_the_write_when_the_source_is_unavailable() -> (
    None
):
    """An inconclusive CheckResult remains tied to the confirmed write."""
    journal, row = _evidence()
    source, _ = map(record, items(journal["events"]))
    source["content_evidence"] = {}
    row["status"] = "evaluated"
    row["check"] = {
        "check_id": "confirmed-result",
        "subject": row["subject"],
        "check": {"id": "check", "revision": "1"},
        "check_name": "source_integrity",
        "through": "2",
        "input": None,
        "checked_at": "2026-01-01T00:00:00Z",
        "outcome": "inconclusive",
        "requirements": [None],
        "gaps": ["Direct source evidence is incomplete"],
    }
    verify_source_checks(journal, [row])
