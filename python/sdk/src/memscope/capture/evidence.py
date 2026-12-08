"""Capture inputs for native recall and model context."""

from typing import Literal, TypedDict

from memscope.capture.fields import bounded_text


class TextFragment(TypedDict):
    """Materialized text from an existing operation boundary."""

    status: Literal["available", "truncated"]
    text: str


class MissingText(TypedDict):
    """Reason that the source has no text to submit."""

    status: Literal["not_captured", "unavailable"]


type CapturedText = TextFragment | MissingText
type OperationStatus = Literal["returned", "failed", "cancelled"]


class ExtractionInputs(TypedDict):
    """The roles of the observed fragments in one extraction request."""

    new_messages: CapturedText
    recent_messages: CapturedText
    existing_memories: CapturedText


def capture_text(value: str | None, *, truncated: bool = False) -> CapturedText:
    """Freeze up to 4096 UTF-8 bytes of an authorized text fragment.

    Args:
        value: Already materialized text, or None when unavailable.
        truncated: Whether the source stopped before completing the text.

    Returns:
        The text and a status that preserves whether it was complete.
    """
    if value is None:
        return {"status": "unavailable"}
    prefix = value[:4096]
    try:
        encoded = prefix.encode()
    except UnicodeEncodeError:
        return {"status": "unavailable"}
    if "\0" in prefix:
        return {"status": "unavailable"}
    if truncated or len(prefix) != len(value) or len(encoded) > 4096:
        return {
            "status": "truncated",
            "text": encoded[:4096].decode(errors="ignore"),
        }
    return {"status": "available", "text": prefix}


def valid_capture(value: CapturedText) -> bool:
    """Check a bounded text fragment before serializing an observation."""
    match value.get("status"):
        case "available" | "truncated":
            text = value.get("text")
            return (
                len(value) == 2
                and type(text) is str
                and (text == "" or bounded_text(text, 4096))
            )
        case "not_captured" | "unavailable":
            return len(value) == 1
        case _:
            return False


class RecallHit(TypedDict):
    """One item in the original native response."""

    native_id: str
    text: str
    mutation_event_id: str | None


class RecallSlot(TypedDict):
    """An explicitly selected position in a captured recall."""

    source_id: str
    event_id: str
    position: int
    native_id: str
