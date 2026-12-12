"""Read known fragments from the pinned native extraction request."""

import re

from memscope.capture.evidence.types import (
    CapturedText,
    ExtractionInputs,
    capture_text,
)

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
