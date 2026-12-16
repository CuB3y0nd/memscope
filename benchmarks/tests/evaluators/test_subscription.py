"""Reject unmetered decisions and any unexpected evaluator capabilities."""

import json

import pytest

from benchmarks.evaluators.subscription import read_turn


def test_requires_one_tool_free_metered_decision() -> None:
    """A valid-looking last message cannot hide another response or tool use."""
    message = json.dumps(
        {
            "type": "item.completed",
            "item": {
                "type": "agent_message",
                "text": '{"verdict": "inconclusive"}',
            },
        }
    ).encode()
    tool = b'{"type":"item.started", "item":{"type":"command_execution"}}'
    counts = {"input_tokens": 2, "cached_input_tokens": 1, "output_tokens": 3}
    completed = json.dumps({"type": "turn.completed", "usage": counts}).encode()
    response = b"\n".join((message, completed))
    assert read_turn(response) == ({"verdict": "inconclusive"}, counts)
    for bad in (
        message,
        b'{"type":"unexpected.tool"}\n' + response,
        tool + b"\n" + response,
        message + b"\n" + response,
        response + b"\n" + completed,
        response.replace(
            b'"cached_input_tokens": 1', b'"cached_input_tokens": 5'
        ),
        completed + b"\n" + message,
    ):
        with pytest.raises(ValueError):
            read_turn(bad)
