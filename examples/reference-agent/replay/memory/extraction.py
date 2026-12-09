"""Capture the pinned Mem0 extraction request at its native Ollama boundary."""

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from memscope import (
    CapturedText,
    Collector,
    ExtractionInputs,
    OperationStatus,
    capture_text,
)

if TYPE_CHECKING:
    from ollama import ChatResponse, Client

_SECTIONS = (
    "Last k Messages",
    "Recently Extracted Memories",
    "Existing Memories",
    "New Messages",
    "Observation Date",
)
_SECTION_HEADING = re.compile(r"\n\n## (" + "|".join(_SECTIONS) + r")\n")


def extraction_inputs(messages: object) -> ExtractionInputs:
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


@contextmanager
def observe_extraction(
    client: Client, collector: Collector, session_id: str, operation_id: str
) -> Iterator[None]:
    """Wrap the reference client's native chat for one Mem0 extraction.

    Args:
        client: Ollama client dedicated to the reference Target.
        collector: Backend Adapter's observation queue.
        session_id: Session submitted to the extraction.
        operation_id: UUID shared with the operation's observed write hooks.

    Yields:
        Control with the hook installed. A streamed response is returned
        intact and its text is marked unavailable. Exceptions and cancellation
        are recorded and propagated. The original method is restored on exit.
    """
    native_chat = client.chat
    native: Callable[..., ChatResponse | Iterator[ChatResponse]] = native_chat

    def observe(
        *args: object, **kwargs: object
    ) -> ChatResponse | Iterator[ChatResponse]:
        """Forward the existing request and classify its observed outcome."""
        inputs = extraction_inputs(kwargs.get("messages"))

        def record(status: OperationStatus, output: CapturedText) -> None:
            try:
                collector.record_extraction(
                    operation_id=operation_id,
                    session_id=session_id,
                    status=status,
                    inputs=inputs,
                    output=output,
                )
            except Exception:
                collector.record_gap(session_id=session_id)

        try:
            response = native(*args, **kwargs)
        except KeyboardInterrupt:
            record("cancelled", {"status": "unavailable"})
            raise
        except Exception:
            record("failed", {"status": "unavailable"})
            raise

        if isinstance(response, Iterator):
            record("returned", {"status": "unavailable"})
        else:
            record(
                "returned",
                capture_text(
                    response.message.content,
                    truncated=response.done_reason == "length",
                ),
            )
        return response

    client.chat = observe  # type: ignore[method-assign, assignment]
    try:
        yield
    finally:
        client.chat = native_chat  # type: ignore[method-assign]
