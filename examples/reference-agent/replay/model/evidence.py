"""Extract authorized evidence from an existing Ollama request."""

import json
from typing import NotRequired, TypedDict

from httpx import Request, RequestNotRead

from replay.tools.sandbox import REPLY_BYTES, ToolResult


class WireRequest(TypedDict):
    """Selected authorized fields from an actual submitted request.

    Attributes:
        memory_context: Memory from the matching task message, when attributable.
        tool_results: Materialized tool response messages in request order.
        context_event_id: Reference to the Journal capture, when queued.
    """

    memory_context: str | None
    tool_results: list[ToolResult]
    context_event_id: NotRequired[str]


def observe_request(
    request: Request, user_content: str | None = None
) -> WireRequest:
    """Inspect the existing payload without consuming a streaming body.

    Args:
        request: Request at the provider client boundary.
        user_content: Exact task message to match when the caller has it.

    Returns:
        The attributable memory fragment and tool results visible in the payload.
    """
    evidence: WireRequest = {"memory_context": None, "tool_results": []}
    if request.url.path != "/api/chat":
        return evidence
    try:
        messages = json.loads(request.content)["messages"]
    except KeyError, RequestNotRead, TypeError, ValueError:
        return evidence
    if not isinstance(messages, list):
        return evidence

    users: list[str] = []
    for message in messages:
        if not isinstance(message, dict) or not isinstance(
            content := message.get("content"), str
        ):
            continue
        if message.get("role") == "user":
            users.append(content)
        if message.get("role") == "tool" and len(content) <= REPLY_BYTES:
            # Ollama strips the framework's tool_call_id from this wire format.
            # Our tool returns its correlation ID with the receipt itself.
            try:
                call_id = json.loads(content)["call_id"]
            except KeyError, TypeError, ValueError:
                call_id = None
            evidence["tool_results"].append(
                {
                    "call_id": call_id if isinstance(call_id, str) else None,
                    "content": content,
                }
            )
    if len(users) == 1 and (user_content is None or users[0] == user_content):
        try:
            fragment = json.loads(users[0])["memory_context"]
        except KeyError, TypeError, ValueError:
            return evidence
        if isinstance(fragment, str):
            evidence["memory_context"] = fragment
    return evidence
