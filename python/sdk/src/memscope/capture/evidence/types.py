"""Typed text, operation, recall, and write evidence from existing boundaries."""

from typing import Literal, NotRequired, TypedDict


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


class RecentMessageSource(TypedDict):
    """An application reference on one observed native history row.

    Attributes:
        start: UTF-8 offset of the message body in the recent messages.
        source_id: Execution source that captured the original input.
        event_id: Original task start.
        input_at: JSON Pointer to the original message body.
    """

    start: int
    source_id: str
    event_id: str
    input_at: str


class ExtractionInputs(TypedDict):
    """Input evidence from one native extraction boundary.

    Attributes:
        new_messages: Newly submitted material in the extraction input.
        recent_messages: Earlier conversation included by the backend.
        existing_memories: Native memory included as extraction context.
        request: Actual submitted request when the adapter captures it.
        recent_message_sources: References at exact recent-message offsets.
    """

    new_messages: CapturedText
    recent_messages: CapturedText
    existing_memories: CapturedText
    request: NotRequired[CapturedText]
    recent_message_sources: NotRequired[list[RecentMessageSource]]


def capture_text(value: str | None, *, truncated: bool = False) -> CapturedText:
    """Describe an immutable authorized string at the observed boundary.

    Args:
        value: Already materialized text, or None when unavailable.
        truncated: Whether the source stopped before completing the text.

    Returns:
        The text and a status that preserves whether it was complete. The
        collector applies its resource budget when recording the observation.
    """
    if type(value) is not str:
        return {"status": "unavailable"}
    return {"status": "truncated" if truncated else "available", "text": value}


def valid_capture(value: CapturedText) -> bool:
    """Check whether a fragment is safe to send in its declared capture state.

    Available and truncated fragments carry materialized text. The collector
    checks its encoding and size separately. Omission and unavailability
    statuses carry only their reason.
    """
    match value.get("status"):
        case "available" | "truncated":
            text = value.get("text")
            return len(value) == 2 and type(text) is str
        case "not_captured" | "unavailable":
            return len(value) == 1
        case _:
            return False


class NativeRevision(TypedDict):
    """One position inside an explicitly qualified storage incarnation.

    Positions are decimal strings so that JSON transports preserve all 64 bits.
    Only the Journal may resolve a returned revision to a particular write.
    """

    native_scope: str
    scope_lifecycle: str
    position: str


class RecallHit(TypedDict):
    """One materialized item from the original native response.

    Attributes:
        native_id: Record identity in the reporting backend.
        text: Text returned at this recall position.
        native_revision: Original search revision in a qualified scope, if known.
    """

    native_id: str
    text: str
    native_revision: NativeRevision | None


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


class NativeWrite(NativeRevision):
    """Commit evidence for a source with a registered isolated write scope.

    Supply the scope, lifecycle, and completed position together. Include
    previous only when the original read and writer boundary identify that
    exact captured predecessor. A qualified single-record write can also
    carry its opaque native user partition.
    """

    update: NotRequired[bool]
    previous: NotRequired[PreviousWrite]
    user_scope: NotRequired[str]
