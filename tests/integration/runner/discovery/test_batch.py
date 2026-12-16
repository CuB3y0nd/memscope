"""Verify original source identity at the grouped screening entry point."""

import json

import pytest

from runner.discovery.batch import read_batch


def test_coalesce_by_extraction_without_collapsing_occurrences() -> None:
    """One extraction may produce two equal claims with different versions."""
    prompt = (
        "## New Messages\nuser: Maybe.\nassistant: Maybe.\n\n\n"
        "## Observation Date\n2026-08-09"
    )
    frame: dict[str, object] = {
        "session_id": "one",
        "messages": [
            {"role": role, "content": "Maybe."}
            for role in ("user", "assistant")
        ],
    }
    base = {
        "session_id": "one",
        "producer_id": "p",
        "producer_epoch": "e",
        "operation_id": "op",
    }
    extraction: dict[str, object] = {
        "source_id": "backend",
        "observation": {
            **base,
            "event_id": "extract",
            "payload": {
                "kind": "operation",
                "name": "extract",
                "status": "returned",
            },
        },
        "content_evidence": {
            "model_request": {
                "status": "available",
                "text": json.dumps(
                    {"messages": [{"role": "user", "content": prompt}]}
                ),
            }
        },
    }

    def write(identity: str, **updates: str) -> dict[str, object]:
        return {
            "source_id": "backend",
            "observed_version_id": identity,
            "observation": {
                **base,
                "event_id": "write" + identity,
                **updates,
                "payload": {
                    "kind": "mutation",
                    "change": "write",
                    "text": "Yes.",
                    "native_id": "native" + identity,
                    "extraction_event_id": "extract",
                },
            },
        }

    claims = read_batch([extraction, write("a"), write("b")], frame)
    assert [c.references["version"] for c in claims] == ["a", "b"]
    assert [m["role"] for m in claims[1].turns] == ["user", "assistant"]
    for other in (
        write("a"),
        write("b", operation_id="other"),
        write("b", producer_epoch="later"),
        {**write("b"), "source_id": "elsewhere"},
        {**write("b"), "observed_version_id": None},
        extraction,
    ):
        with pytest.raises(ValueError):
            read_batch([extraction, write("a"), other], frame)
