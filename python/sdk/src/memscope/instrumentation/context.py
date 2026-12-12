"""Validate declared message spans against an observed client submission."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypedDict

from memscope.capture.evidence.fields import bounded_text
from memscope.capture.evidence.types import RecallSlot
from memscope.capture.task import SubmittedMemory

_LIMIT = 8
_ROLE_BYTES = 64
_FRAGMENT_BYTES = 4 * 1024


class Origin(TypedDict):
    """An actual textual insertion and its original returned recall slots."""

    message_index: int
    span: tuple[int, int]
    sources: list[tuple[object, int]]


@dataclass(frozen=True, slots=True)
class RecallEvidence:
    """Receipt and original positions tied to one actual result object."""

    result: object
    event_id: str
    slots: tuple[RecallSlot, ...]
    matches_slot: Callable[[int], bool]

    def at(self, position: int) -> RecallSlot | None:
        """Resolve an original position only while its native slot still matches."""
        if 0 <= position < len(self.slots) and self.matches_slot(position):
            return self.slots[position]
        return None


@dataclass(frozen=True, slots=True)
class _Insertion:
    """Freeze a proposed text insertion for later provider-boundary matching."""

    message: object
    role: str
    index: int
    span: tuple[int, int]
    text: str
    sources: list[tuple[RecallEvidence, int]]


@dataclass(frozen=True, slots=True)
class ContextHint:
    """An optional declaration tied to one task and one actual messages list."""

    messages: object
    insertions: tuple[_Insertion, ...]

    @classmethod
    def capture(
        cls,
        messages: object,
        origins: list[Origin],
        recalls: list[RecallEvidence],
    ) -> ContextHint:
        """Retain authorized hits and bounded positions without rewriting either."""
        insertions = []
        if type(origins) is not list or len(origins) > _LIMIT:
            return cls(messages, ())
        for origin in origins:
            if type(origin) is not dict:
                continue
            index = origin.get("message_index")
            span = origin.get("span")
            declared = origin.get("sources")
            if (
                type(index) is not int
                or type(span) is not tuple
                or len(span) != 2
                or type(declared) is not list
                or not 0 < len(declared) <= _LIMIT
            ):
                continue
            fragment = _text_at(messages, index, span)
            sources = []
            for item in declared:
                if type(item) is not tuple or len(item) != 2:
                    continue
                original, position = item
                if type(position) is not int:
                    continue
                candidates = [
                    recall for recall in recalls if recall.result is original
                ]
                if (
                    len(candidates) == 1
                    and candidates[0].at(position) is not None
                ):
                    sources.append((candidates[0], position))
            if fragment is not None and sources and type(messages) is list:
                message = messages[index]
                role = message.get("role")
                if type(role) is str and bounded_text(role, _ROLE_BYTES):
                    insertions.append(
                        _Insertion(
                            message, role, index, span, fragment, sources
                        )
                    )
        return cls(messages, tuple(insertions))

    def submitted(
        self, original: object, submitted: object
    ) -> list[SubmittedMemory]:
        """Retain only declared spans that survive actual client serialization."""
        if original is not self.messages:
            return []
        memories: list[SubmittedMemory] = []
        for item in self.insertions:
            if (
                type(original) is not list
                or item.index >= len(original)
                or original[item.index] is not item.message
                or _text_at(original, item.index, item.span, item.role)
                != item.text
                or _text_at(submitted, item.index, item.span, item.role)
                != item.text
            ):
                continue
            sources = [
                slot
                for recall, position in item.sources
                if (slot := recall.at(position)) is not None
            ]
            if sources:
                memories.append(
                    {
                        "injected": {"status": "available", "text": item.text},
                        "sources": sources,
                    }
                )
        return memories


def _text_at(
    messages: object, index: int, span: tuple[int, int], role: str | None = None
) -> str | None:
    """Read a bounded Unicode slice from the supported materialized shape."""
    if (
        type(messages) is not list
        or type(index) is not int
        or not 0 <= index < len(messages)
        or type(messages[index]) is not dict
    ):
        return None
    actual_role = messages[index].get("role")
    if role is not None and (
        type(actual_role) is not str or role != actual_role
    ):
        return None
    start, end = span
    content = messages[index].get("content")
    if (
        type(content) is not str
        or type(start) is not int
        or type(end) is not int
        or not 0 <= start < end <= len(content)
        or end - start > _FRAGMENT_BYTES
    ):
        return None
    fragment = content[start:end]
    return fragment if bounded_text(fragment, _FRAGMENT_BYTES) else None
