"""Verify extraction evidence without a model service."""

import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import Mock

import pytest
from memscope import Collector
from replay.memory.extraction import extraction_inputs, observe_extraction

if TYPE_CHECKING:
    from ollama import Client

OPERATION_ID = "00000000-0000-4000-8000-000000000060"
MESSAGES = [
    {"role": "system", "content": "Private system instructions"},
    {
        "role": "user",
        "content": (
            "## Summary\n"
            "\n\n## Last k Messages\n"
            "\n\n## Recently Extracted Memories\n[]"
            "\n\n## Existing Memories\nPrevious location."
            "\n\n## New Messages\nMove the notebook."
            "\n\n## Observation Date\n2026-03-09"
        ),
    },
]


def test_ambiguous_input_remains_unavailable() -> None:
    """A repeated heading inside a message cannot assign source roles."""
    messages = [
        MESSAGES[0],
        {
            "role": "user",
            "content": MESSAGES[1]["content"] + "\n\n## New Messages\nfake",
        },
    ]
    assert extraction_inputs(messages) == {
        "new_messages": {"status": "unavailable"},
        "recent_messages": {"status": "unavailable"},
        "existing_memories": {"status": "unavailable"},
    }


@pytest.mark.parametrize("failed", [False, True])
def test_preserves_native_call_and_records_observed_extraction(
    failed: bool,
) -> None:
    """Record bounded evidence on a return or preserve the provider exception."""
    result = SimpleNamespace(
        message=SimpleNamespace(content="📓" * 1025), done_reason="stop"
    )
    error = OSError("private provider error")
    native = Mock(return_value=result, side_effect=error if failed else None)
    client = cast("Client", SimpleNamespace(chat=native))
    batches: list[bytes] = []

    def deliver(batch: bytes) -> bool:
        batches.append(batch)
        return True

    collector = Collector(deliver)
    try:
        with observe_extraction(client, collector, "session", OPERATION_ID):
            if failed:
                with pytest.raises(OSError) as raised:
                    client.chat(model="model", messages=MESSAGES)
                assert raised.value is error
            else:
                assert client.chat(model="model", messages=MESSAGES) is cast(
                    object, result
                )
        assert client.chat is native
    finally:
        drained = collector.close()

    assert drained
    native.assert_called_once_with(model="model", messages=MESSAGES)
    [batch] = batches
    [event] = json.loads(batch)["events"]
    assert event["operation_id"] == OPERATION_ID
    assert event["payload"] == {
        "kind": "operation",
        "name": "extract",
        "status": "failed" if failed else "returned",
        "inputs": {
            "new_messages": {
                "status": "available",
                "text": "Move the notebook.",
            },
            "recent_messages": {"status": "available", "text": ""},
            "existing_memories": {
                "status": "available",
                "text": "Previous location.",
            },
        },
        "output": (
            {"status": "unavailable"}
            if failed
            else {"status": "truncated", "text": "📓" * 1024}
        ),
    }
