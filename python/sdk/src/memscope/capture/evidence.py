"""Capture inputs for native recall and model context."""

from typing import Literal, Required, TypedDict

from memscope.capture.fields import bounded_text


class TextFragment(TypedDict):
    """Materialized text from an existing operation boundary.

    Attributes:
        status: Whether the entire observed string or a bounded prefix is present.
        text: Captured UTF-8 text, including the empty string if observed.
    """

    status: Literal["available", "truncated"]
    text: str


class MissingText(TypedDict):
    """Evidence state for an absent text field.

    Attributes:
        status: An intentional omission or a source that could not obtain text.
    """

    status: Literal["not_captured", "unavailable"]


type CapturedText = TextFragment | MissingText
type OperationStatus = Literal["returned", "failed", "cancelled"]


class ExtractionInputs(TypedDict):
    """Three input roles at one native extraction boundary.

    Attributes:
        new_messages: Newly submitted material in the extraction input.
        recent_messages: Earlier conversation included by the backend.
        existing_memories: Native memory included as extraction context.
    """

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
    """Check whether a fragment is safe to send in its declared capture state.

    Available and truncated fragments carry bounded UTF-8 text. Omission and
    unavailability statuses carry only their reason.
    """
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
    """One materialized item from the original native response.

    Attributes:
        native_id: Record identity in the reporting backend.
        text: Text returned at this recall position.
        mutation_event_id: Source-local write event when its origin was observed.
    """

    native_id: str
    text: str
    mutation_event_id: str | None


class RecallSlot(TypedDict):
    """A claim that submitted text came from a specific native recall position.

    Attributes:
        source_id: Registered Backend Adapter that reported the recall.
        event_id: Recall event ID in that source.
        position: Zero-based index in the original ordered response.
        native_id: Native record returned at that index.
    """

    source_id: str
    event_id: str
    position: int
    native_id: str


class PreviousWrite(TypedDict):
    """Exact predecessor observed by the original update read.

    Attributes:
        event_id: Source-local event that captured the earlier commit.
        position: Canonical decimal native position of that commit.
        text: Exact content returned by the update's existing read.
    """

    event_id: str
    position: str
    text: str


class NativeWrite(TypedDict, total=False):
    """Commit evidence for a source with a registered isolated write scope.

    Supply the scope, lifecycle, and completed position together. Include
    previous only when the original read and writer boundary identify that
    exact captured predecessor.
    """

    native_scope: Required[str]
    scope_lifecycle: Required[str]
    position: Required[str]
    previous: PreviousWrite
