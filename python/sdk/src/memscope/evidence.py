"""Capture inputs for native recall and model context."""

from typing import TypedDict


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
