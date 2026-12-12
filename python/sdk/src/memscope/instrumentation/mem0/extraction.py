"""Observe the provider calls Mem0 already makes during extraction."""

import re
from collections.abc import Callable
from contextlib import suppress
from contextvars import ContextVar
from functools import wraps
from typing import cast

from memscope.capture.collector import Collector
from memscope.capture.evidence.types import (
    CapturedText,
    ExtractionInputs,
    OperationStatus,
    capture_text,
)
from memscope.instrumentation.instances import Placement, argument, attach
from memscope.instrumentation.mem0.operation import MemoryCall
from memscope.instrumentation.ollama import response_message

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
    collector: Collector,
    calls: ContextVar[MemoryCall | None],
) -> None:
    """Observe the pinned Mem0 extraction client's already materialized messages."""
    native = cast("Callable[..., object]", getattr(client, "chat", None))

    def capture(
        call: MemoryCall,
        status: OperationStatus,
        messages: object,
        response: object = None,
    ) -> None:
        with suppress(Exception):
            if call.session_id is None:
                call.record_gap(collector)
                return
            message = response_message(response)
            text = message.get("content") if message is not None else None
            collector.record_extraction(
                operation_id=call.operation_id,
                session_id=call.session_id,
                run_id=call.run_id,
                status=status,
                inputs=_extraction_inputs(messages),
                output=capture_text(
                    text if type(text) is str else None,
                    truncated=message is not None
                    and vars(response).get("done_reason") == "length",
                ),
            )

    @wraps(native)
    def observe(*args: object, **kwargs: object) -> object:
        call = calls.get()
        try:
            response = native(*args, **kwargs)
        except KeyboardInterrupt:
            if call is not None:
                capture(
                    call, "cancelled", argument(args, kwargs, 1, "messages")
                )
            raise
        except Exception:
            if call is not None:
                capture(call, "failed", argument(args, kwargs, 1, "messages"))
            raise
        if call is not None:
            capture(
                call,
                "returned",
                argument(args, kwargs, 1, "messages"),
                response,
            )
        return response

    attach(client, marker, {"chat": observe})
