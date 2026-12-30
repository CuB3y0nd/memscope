"""Verify the isolated Kimi Code provider and its actual usage boundary."""

import json

import pytest
from memscope_runner.workflow.providers.kimi.runtime import (
    _decision,
    _investigation_activity,
    _usage,
    result,
)

_SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string"}},
    "required": ["verdict"],
    "additionalProperties": False,
}
_MODEL = "kimi-code/k3.1-pro"


def _wire_records(usages: list[dict[str, object]]) -> str:
    return "".join(
        json.dumps(
            {
                "type": "usage.record",
                "agentId": "main",
                "model": _MODEL,
                "usage": usage,
                "usageScope": "turn",
            }
        )
        + "\n"
        for usage in usages
    )


def _events(messages: list[dict[str, object]]) -> str:
    return "\n".join(
        json.dumps(message)
        for message in [
            {"role": "meta", "type": "system.version", "version": "2.11.0"},
            *messages,
            {
                "role": "meta",
                "type": "session.resume_hint",
                "session_id": "session_6b163b70-57dd-43d2-a212-9ea1cd3d963f",
            },
        ]
    )


def test_reads_remote_usage_from_a_tool_free_review() -> None:
    """Keep provider token buckets after validating the review answer."""
    reply = result(
        {
            "events": _events(
                [{"role": "assistant", "content": '{"verdict":"ok"}'}]
            ),
            "wire": _wire_records(
                [
                    {
                        "inputOther": 100,
                        "inputCacheRead": 20,
                        "inputCacheCreation": 3,
                        "output": 9,
                    }
                ]
            ),
        },
        model=_MODEL,
        review={"schema": _SCHEMA},
    )
    assert reply["answer"] == {"verdict": "ok"}
    assert reply["tools"] == []
    assert reply["usage"] == {
        "method": "kimi_code_oauth",
        "input_tokens": 123,
        "cached_input_tokens": 20,
        "output_tokens": 9,
    }


def test_reads_admitted_investigation_calls_and_usage() -> None:
    """Keep the actual admitted calls and sum their remote usage."""
    reply = result(
        {
            "events": _events(
                [
                    {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "mcp__memscope__investigation_context"
                                }
                            }
                        ],
                    },
                    {"role": "tool", "content": "context"},
                    {
                        "role": "assistant",
                        "tool_calls": [
                            {"name": "mcp__memscope__submit_hypothesis"}
                        ],
                    },
                ]
            ),
            "wire": _wire_records(
                [
                    {"inputOther": 100, "inputCacheRead": 20, "output": 9},
                    {"inputOther": 30, "inputCacheCreation": 4, "output": 7},
                ]
            ),
            "proposal_recorded": True,
        },
        model=_MODEL,
        review=None,
    )
    assert reply["tools"] == ["investigation_context", "submit_hypothesis"]
    assert reply["proposal_recorded"] is True
    assert reply["usage"] == {
        "method": "kimi_code_oauth",
        "input_tokens": 154,
        "cached_input_tokens": 20,
        "output_tokens": 16,
    }


def test_retains_usage_when_the_analyst_abstains() -> None:
    """Treat a bounded abstention as completed, metered work."""
    reply = result(
        {
            "events": _events(
                [
                    {
                        "role": "assistant",
                        "tool_calls": [
                            {"name": "mcp__memscope__investigation_context"}
                        ],
                    },
                    {"role": "tool", "content": "context"},
                    {"role": "assistant", "content": "missing_control"},
                ]
            ),
            "wire": _wire_records([{"inputOther": 100, "output": 4}]),
            "proposal_recorded": False,
        },
        model=_MODEL,
        review=None,
    )
    assert reply["tools"] == ["investigation_context"]
    assert reply["abstention"] == "missing_control"
    assert reply["proposal_recorded"] is False
    assert reply["usage"] == {
        "method": "kimi_code_oauth",
        "input_tokens": 100,
        "cached_input_tokens": 0,
        "output_tokens": 4,
    }


def test_rejects_unapproved_investigation_tools() -> None:
    """The global MCP wildcard never admits a built-in shell tool."""
    events = (
        b'{"role":"assistant","tool_calls":[{"name":"Bash"}]}\n'
        b'{"role":"meta","type":"session.resume_hint","session_id":"one"}\n'
    )
    with pytest.raises(ValueError, match="unapproved tool"):
        _investigation_activity(events)


@pytest.mark.parametrize(
    "event",
    [
        {
            "role": "assistant",
            "content": '{"verdict":"ok"}',
            "tool_calls": [{}],
        },
        {"role": "tool", "type": "tool.call", "content": "unexpected"},
    ],
)
def test_rejects_tool_events(event: dict[str, object]) -> None:
    """A structured answer cannot smuggle tool activity into the turn."""
    events = (
        json.dumps({"role": "assistant", "content": '{"verdict":"ok"}'})
        + "\n"
        + json.dumps(event)
        + "\n"
        + json.dumps(
            {
                "role": "meta",
                "type": "session.resume_hint",
                "session_id": "session",
            }
        )
    ).encode()
    with pytest.raises(ValueError):
        _decision(events, _SCHEMA)


def test_rejects_response_outside_the_schema() -> None:
    """Kimi has no output-schema flag, so Core's provider validates the result."""
    events = (
        b'{"role":"assistant","content":"{\\"verdict\\":\\"ok\\",\\"extra\\":true}"}\n'
        b'{"role":"meta","type":"session.resume_hint","session_id":"session"}\n'
    )
    with pytest.raises(ValueError, match="approved schema"):
        _decision(events, _SCHEMA)


def test_rejects_estimated_usage() -> None:
    """Never report local token estimates as provider-measured accounting."""
    wire = _wire_records(
        [{"inputOther": 10, "output": 2, "source": "estimated"}]
    )
    with pytest.raises(ValueError, match="estimated or incomplete"):
        _usage(wire.encode(), _MODEL)
