"""Observe the provider calls Mem0 already makes during extraction."""

import re
from contextvars import ContextVar

from memscope.capture.evidence.types import (
    CapturedText,
    ExtractionInputs,
    OperationStatus,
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
            identity = record_extraction(
                call.collector,
                operation_id=call.operation_id,
                session_id=call.session_id,
                run_id=call.run_id,
                status=status,
                inputs=_extraction_inputs(request.body.get("messages")),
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
