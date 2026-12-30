"""Run isolated Kimi Code reviews and evidence-scoped MCP investigations."""

import json
import os

from jsonschema import ValidationError, validate  # type: ignore[import-untyped]

from memscope_runner.fields import integer, items, record, text

_MAX_INVESTIGATION_STEPS = 32
_TOOLS = (
    "investigation_context",
    "read_linked_evidence",
    "read_published_result",
    "submit_hypothesis",
)


def account_environment() -> dict[str, str]:
    """Supply the owner-side image and login path to the trusted worker."""
    return {
        key: os.environ[key]
        for key in (
            "PATH",
            "HOME",
            "KIMI_CODE_HOME",
            "XDG_RUNTIME_DIR",
            "DOCKER_HOST",
            "HTTPS_PROXY",
            "https_proxy",
            "MEMSCOPE_KIMI_IMAGE",
        )
        if key in os.environ
    }


def result(
    response: dict[str, object],
    *,
    model: str,
    review: dict[str, object] | None,
) -> dict[str, object]:
    """Validate the one isolated turn and reconcile its remote usage."""
    events = text(response["events"]).encode()
    usage = _usage(text(response["wire"]).encode(), model)
    if review is None:
        _session_id(events)
        tools, abstention = _investigation_activity(events)
        proposed = (
            "submit_hypothesis" in tools
            and response.get("proposal_recorded") is True
        )
        return {
            "tools": tools,
            "usage": usage,
            "proposal_recorded": proposed,
            "abstention": None if proposed else abstention,
        }
    answer, _ = _decision(events, review["schema"])
    return {
        "status": "completed",
        "answer": answer,
        "tools": [],
        "usage": usage,
    }


def _session_id(events: bytes) -> str:
    """Require exactly one fresh session hint in the captured stream."""
    hints = [
        event.get("session_id")
        for line in events.splitlines()
        if (event := record(json.loads(line))).get("type")
        == "session.resume_hint"
        and event.get("role") == "meta"
    ]
    if len(hints) != 1 or not isinstance(hints[0], str) or not hints[0]:
        raise ValueError("Expected one fresh Kimi Code session")
    return hints[0]


def _decision(
    events: bytes, output_schema: object
) -> tuple[dict[str, object], str]:
    """Accept one structured response without any tool activity."""
    message = None
    session_id = None
    for line in events.splitlines():
        event = record(json.loads(line))
        role = event.get("role")
        kind = event.get("type")
        if role == "assistant":
            content = event.get("content")
            if (
                message is not None
                or not isinstance(content, str)
                or event.get("tool_calls")
            ):
                raise ValueError("Expected one structured Kimi Code response")
            message = record(json.loads(content))
            try:
                validate(message, output_schema)
            except ValidationError as error:
                raise ValueError(
                    "Kimi Code response does not match the approved schema"
                ) from error
        elif role == "meta" and kind == "session.resume_hint":
            candidate = event.get("session_id")
            if session_id is not None or not isinstance(candidate, str):
                raise ValueError("Expected one fresh Kimi Code session")
            session_id = candidate
        elif role != "meta" or kind != "system.version":
            raise ValueError("Unexpected tool or event in the Kimi Code turn")
    if message is None or session_id is None:
        raise ValueError(
            "Kimi Code response or session identity is unavailable"
        )
    return message, session_id


def _investigation_activity(events: bytes) -> tuple[list[str], str | None]:
    """Accept scoped calls and a bounded reason from the final message."""
    calls: list[str] = []
    final = None
    for line in events.splitlines():
        event = record(json.loads(line))
        role = event.get("role")
        kind = event.get("type")
        if role == "assistant":
            tool_calls = items(event.get("tool_calls", []))
            content = event.get("content")
            final = (
                content.strip()
                if not tool_calls and isinstance(content, str)
                else None
            )
            for raw in tool_calls:
                call = record(raw)
                name = call.get("name")
                if name is None and isinstance(call.get("function"), dict):
                    name = record(call["function"]).get("name")
                if name not in tuple(
                    f"mcp__memscope__{tool}" for tool in _TOOLS
                ):
                    raise ValueError("Kimi Code attempted an unapproved tool")
                calls.append(str(name).removeprefix("mcp__memscope__"))
        elif role == "tool":
            continue
        elif role != "meta" or kind not in (
            "system.version",
            "session.resume_hint",
        ):
            raise ValueError("Unexpected event in the Kimi Code investigation")
    if (
        not calls
        or calls[0] != "investigation_context"
        or len(calls) > _MAX_INVESTIGATION_STEPS
    ):
        raise ValueError(
            "Kimi Code did not complete the admitted investigation"
        )
    return calls, final if final in (
        "inconclusive",
        "unsupported_task",
        "missing_control",
    ) else None


def _usage(captured: bytes, model: str) -> dict[str, object]:
    """Sum only this ephemeral session's complete remote model requests."""
    totals = {"other": 0, "cached": 0, "creation": 0, "output": 0}
    records = 0
    for line in captured.splitlines():
        event = record(json.loads(line))
        if event.get("type") != "usage.record":
            continue
        records += 1
        if (
            records > 128
            or event.get("agentId") != "main"
            or event.get("usageScope") != "turn"
            or event.get("model") != model
        ):
            raise ValueError("Kimi Code returned an unrelated usage scope")
        usage = record(event["usage"])
        if usage.get("source", "remote") != "remote":
            raise ValueError("Kimi Code usage is estimated or incomplete")
        values = {
            "other": integer(usage["inputOther"]),
            "cached": integer(usage.get("inputCacheRead", 0)),
            "creation": integer(usage.get("inputCacheCreation", 0)),
            "output": integer(usage["output"]),
        }
        if min(values.values()) < 0:
            raise ValueError("Kimi Code returned negative token accounting")
        for key, value in values.items():
            totals[key] += value
    if not records:
        raise ValueError("Kimi Code usage evidence is unavailable")
    return {
        "method": "kimi_code_oauth",
        "input_tokens": totals["other"] + totals["cached"] + totals["creation"],
        "cached_input_tokens": totals["cached"],
        "output_tokens": totals["output"],
    }
