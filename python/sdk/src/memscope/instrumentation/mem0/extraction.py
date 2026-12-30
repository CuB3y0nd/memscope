"""Observe the provider calls Mem0 already makes during extraction."""

import json
import re
from collections.abc import Callable
from contextvars import ContextVar
from functools import wraps

from memscope.capture.evidence.fields import bounded_text, event_id
from memscope.capture.evidence.types import (
    CapturedText,
    ExtractionInputs,
    OperationStatus,
    RecentMessageSource,
    capture_text,
)
from memscope.capture.memory import record_extraction
from memscope.instrumentation.instances import Placement
from memscope.instrumentation.mem0.operation import MemoryCall
from memscope.instrumentation.openai_chat import (
    ChatObservation,
    SubmittedChat,
    observe_chat,
    permitted_text_request,
    response_message,
)

_SECTIONS = (
    "Last k Messages",
    "Recently Extracted Memories",
    "Existing Memories",
    "New Messages",
    "Observation Date",
)
_SECTION_HEADING = re.compile(r"\n\n## (" + "|".join(_SECTIONS) + r")\n")


def observe_history(
    native: Callable[..., object], calls: ContextVar[MemoryCall | None]
) -> Callable[..., object]:
    """Observe the rows returned by the native history call without rereading."""

    @wraps(native)
    def read(*args: object, **kwargs: object) -> object:
        result = native(*args, **kwargs)
        call = calls.get()
        if call is None:
            return result
        call.recent_messages = ()
        if type(result) is not list or len(result) > 10:
            return result
        rows = []
        for row in result:
            if type(row) is not dict:
                return result
            role, content, name = (
                row.get("role"),
                row.get("content"),
                row.get("name"),
            )
            if type(role) is not str or type(content) is not str:
                return result
            rows.append((role, content, name if type(name) is str else None))
        call.recent_messages = tuple(rows)
        return result

    return read


def _recent_sources(
    recent: CapturedText, rows: tuple[tuple[str, str, str | None], ...]
) -> list[RecentMessageSource]:
    """Locate named rows only in the exact ordered transcript sent for review."""
    if recent["status"] != "available" or recent["text"] != "".join(
        f"{role}: {body}\n" for role, body, _ in rows
    ):
        return []
    results: list[RecentMessageSource] = []
    start = 0
    for role, body, name in rows:
        start += len(f"{role}: ".encode())
        if (
            role == "user"
            and name
            and name.startswith("memscope:")
            and len(name) <= 1024
        ):
            try:
                value: object = json.loads(name.removeprefix("memscope:"))
            except ValueError, RecursionError:
                value = None
            match value:
                case [str(source), str(identity), str(pointer)] if (
                    bounded_text(source, 128)
                    and event_id(identity)
                    and bounded_text(pointer, 256)
                    and pointer.startswith("/")
                ):
                    results.append(
                        {
                            "start": start,
                            "source_id": source,
                            "event_id": identity,
                            "input_at": pointer,
                        }
                    )
        start += len(body.encode()) + 1
    return results


def _extraction_inputs(messages: object) -> ExtractionInputs:
    """Read known fragments from the materialized provider request.

    Ambiguous headings are possible in user-authored text. Require each
    boundary once before interpreting any section's provenance.

    Args:
        messages: Existing request messages from the pinned extraction call.

    Returns:
        Observed input fragments, or unavailable statuses if the request
        shape or section markers cannot establish the boundaries.
    """
    unavailable: CapturedText = {"status": "unavailable"}
    inputs: ExtractionInputs = {
        "new_messages": unavailable,
        "recent_messages": unavailable,
        "existing_memories": unavailable,
    }
    if (
        type(messages) is not list
        or len(messages) != 2
        or type(messages[1]) is not dict
        or messages[1].get("role") != "user"
    ):
        return inputs
    content = messages[1].get("content")
    if type(content) is not str:
        return inputs

    headings = _SECTION_HEADING.finditer(content)
    positions: list[tuple[int, int]] = []
    for expected in _SECTIONS:
        heading = next(headings, None)
        if heading is None or heading.group(1) != expected:
            return inputs
        positions.append(heading.span())
    if next(headings, None) is not None:
        return inputs

    def section(start: int) -> CapturedText:
        return capture_text(
            content[positions[start][1] : positions[start + 1][0]]
        )

    return {
        "new_messages": section(3),
        "recent_messages": section(0),
        "existing_memories": section(2),
    }


def observe_extraction(
    client: object,
    marker: Placement,
    calls: ContextVar[MemoryCall | None],
) -> None:
    """Observe the existing extraction request separately from task model use."""

    def observe(arguments: dict[str, object]) -> ChatObservation | None:
        call = calls.get()
        if call is None:
            return None
        extracted = call.extracted_writes
        if extracted is not None:
            extracted.requests += 1

        def capture(
            request: SubmittedChat | None,
            response: object,
            status: OperationStatus,
        ) -> None:
            if call.session_id is None or request is None:
                call.record_gap()
                return
            message, truncated = response_message(response)
            text = message.get("content") if message is not None else None
            inputs = _extraction_inputs(request.body.get("messages"))
            if sources := _recent_sources(
                inputs["recent_messages"], call.recent_messages
            ):
                inputs["recent_message_sources"] = sources
            identity = record_extraction(
                call.collector,
                operation_id=call.operation_id,
                session_id=call.session_id,
                run_id=call.run_id,
                status=status,
                inputs=inputs,
                request=capture_text(
                    request.text
                    if permitted_text_request(request.body)
                    else None
                ),
                output=capture_text(
                    text if type(text) is str else None,
                    truncated=truncated,
                ),
            )
            if (
                extracted is not None
                and extracted.requests == 1
                and status == "returned"
                and type(text) is str
                and not truncated
            ):
                extracted.event_id = identity

        return ChatObservation(capture)

    observe_chat(client, marker, observe)
