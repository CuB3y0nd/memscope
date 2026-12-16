"""Every investigation must resolve the same, bounded original evidence."""

import json

import pytest

from benchmarks.evaluators.investigation.reader import MAX_READS, Catalog
from benchmarks.evaluators.investigation.turn import verify


def test_search_preserves_occurrences_and_reports_truncation() -> None:
    """A repeated term never collapses speakers or crosses into the answer."""
    entries = {f"G1/T{i}": "user: text" for i in range(15)}
    view = Catalog({**entries, "trace": "text", "G10/T1": "other"})
    page = json.loads(view.lookup("search", "TeXt"))
    assert page["total"] == 15
    assert len(page["matches"]) == 12
    assert json.loads(view.lookup("inspect", "G1")) == entries
    assert view.lookup("inspect", "unlisted") == "{}"
    for _ in range(MAX_READS - view.calls):
        assert view.lookup("inspect", "G1/T2") != "{}"
    assert view.lookup("inspect", "trace") == "Read limit reached."


def test_edited_evidence_or_an_unapproved_operation_invalidates_the_turn() -> (
    None
):
    """Check exact response bytes, tool identity and the final usage receipt."""
    entries = {"G0/T0": "user: tentative"}
    call = {
        "type": "mcp_tool_call",
        "id": "one",
        "server": "evidence",
        "tool": "inspect",
        "arguments": {"ref": "G0/T0"},
    }
    result = {"content": [{"type": "text", "text": json.dumps(entries)}]}
    usage = {
        "input_tokens": 120,
        "cached_input_tokens": 50,
        "output_tokens": 25,
    }
    answer = {
        "distorted": "yes",
        "submitted": "no",
        "repeated": "no",
        "citations": ["G0/T0"],
        "basis": "A possibility became a decision.",
        "change": "Restore the qualification.",
    }
    events = [
        {"type": "item.started", "item": call},
        {
            "type": "item.completed",
            "item": {
                **call,
                "result": result,
                "status": "completed",
                "error": None,
            },
        },
        {
            "type": "item.completed",
            "item": {"type": "agent_message", "text": json.dumps(answer)},
        },
        {"type": "turn.completed", "usage": usage},
    ]
    raw = "\n".join(map(json.dumps, events)).encode()
    observed = verify(raw, entries, {})
    assert observed.opened == {"G0/T0"}
    assert observed.reads == 1 and observed.usage == usage
    for changed in (
        raw.replace(b"tentative", b"definite"),
        raw.replace(b"evidence", b"alternate"),
        raw.replace(b"Restore the qualification.", b""),
        raw.replace(b"yes", b"maybe"),
        raw.replace(b"item.started", b"unknown_event"),
        raw.split(b"\n", 1)[1],
        raw.rsplit(b"\n", 1)[0],
    ):
        with pytest.raises(ValueError):
            verify(changed, entries, {})
