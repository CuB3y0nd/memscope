"""Verify that native ingestion preserves known source roles and text."""

import pytest
from replay.memory.store import _native_message

from benchmarks.inputs.schema import Message


@pytest.mark.parametrize("role", ["user", "assistant"])
def test_preserves_original_turn(role: str) -> None:
    """Use the published role and content without rewriting the speaker."""
    message = Message("turn-1", role, "speaker-a", "Original text.\n", "1")
    assert _native_message(message) == {
        "role": role,
        "content": "Original text.\n",
    }


@pytest.mark.parametrize("role", [None, "tool"])
def test_rejects_unsupported_turn(role: str | None) -> None:
    """Reject a named speaker's turn when its role cannot be replayed."""
    message = Message("turn-1", role, "speaker-a", "Original text.", "1")
    with pytest.raises(ValueError, match="Unsupported textual turn"):
        _native_message(message)
