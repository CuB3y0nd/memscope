"""Validate declared message spans against an observed client submission."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypedDict

from memscope.capture.evidence.fields import bounded_text
from memscope.capture.evidence.types import RecallHit, RecallSlot
from memscope.capture.task import SubmittedMemory
from memscope.protection import PlannedRecall

_LIMIT = 8
_ROLE_BYTES = 64
_FRAGMENT_BYTES = 4 * 1024
MAX_REQUEST_MESSAGES = 256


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
    hits: tuple[RecallHit, ...]

    def at(self, position: int) -> RecallSlot | None:
        """Resolve an original position only while its native slot still matches."""
        if 0 <= position < len(self.slots) and self.matches_slot(position):
            return self.slots[position]
        return None

    def planned_at(self, position: int) -> PlannedRecall | None:
        """Bind the requested slot to its original native identity and body."""
        slot = self.at(position)
        if slot is None:
            return None
        hit = self.hits[position]
        return PlannedRecall(
            slot["source_id"],
            hit["native_id"],
            hit["native_revision"],
            hit["text"],
        )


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
    declared: tuple[tuple[str, str], ...] | None = None
    complete: bool = False

    @classmethod
    def capture(
        cls,
        messages: object,
        origins: list[Origin],
        recalls: list[RecallEvidence],
        *,
        complete: bool = False,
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
            if len(sources) != len(declared):
                complete = False
            if fragment is not None and sources and type(messages) is list:
                message = messages[index]
                role = message.get("role")
                if type(role) is str and bounded_text(role, _ROLE_BYTES):
                    insertions.append(
                        _Insertion(
                            message, role, index, span, fragment, sources
                        )
                    )
        return cls(
            messages,
            tuple(insertions),
            _text_messages(messages),
            complete and len(insertions) == len(origins),
        )

    def submitted(
        self, original: object, submitted: object
    ) -> tuple[list[SubmittedMemory], bool]:
        """Verify actual spans and qualify the explicitly exhaustive text mapping."""
        if original is not self.messages:
            # Frameworks can serialize the declared prefix into fresh objects.
            # Match every plain message in that prefix, in order and at the
            # actual client boundary. The full request may still be incomplete.
            if (
                self.declared is None
                or _text_messages(self.messages) != self.declared
            ):
                return [], False
            end = max(
                (item.index + 1 for item in self.insertions),
                default=len(self.declared),
            )
            prefix = self.declared[:end]
            if not _matches_prefix(original, prefix) or not _matches_prefix(
                submitted, prefix
            ):
                return [], False
        memories: list[SubmittedMemory] = []
        complete = (
            self.complete
            and self.declared is not None
            and _text_messages(original) == self.declared
            and _text_messages(submitted) == self.declared
        )
        for item in self.insertions:
            if (
                type(self.messages) is not list
                or item.index >= len(self.messages)
                or self.messages[item.index] is not item.message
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
            complete = complete and len(sources) == len(item.sources)
            if sources:
                memories.append(
                    {
                        "injected": {"status": "available", "text": item.text},
                        "sources": sources,
                    }
                )
        return memories, complete and len(memories) == len(self.insertions)

    def planned_recalls(
        self, messages: object, origins: list[Origin]
    ) -> list[PlannedRecall] | None:
        """Attach the original native proof to each validated planned slot."""
        memories, _ = self.submitted(messages, messages)
        if len(memories) != len(origins) or any(
            len(memory["sources"]) != len(origin["sources"])
            for memory, origin in zip(memories, origins, strict=True)
        ):
            return None
        selected = {}
        for item in self.insertions:
            for recall, position in item.sources:
                slot = recall.slots[position]
                planned = recall.planned_at(position)
                if planned is None:
                    return None
                selected[(slot["source_id"], slot["event_id"], position)] = (
                    planned
                )
        return list(selected.values())


def _matches_prefix(
    value: object, declared: tuple[tuple[str, str], ...]
) -> bool:
    """Match a qualified text prefix without interpreting later tool messages."""
    return (
        type(value) is list
        and _text_messages(value[: len(declared)]) == declared
    )


def _text_messages(value: object) -> tuple[tuple[str, str], ...] | None:
    """Snapshot the entire bounded text input for exhaustive mapping."""
    if type(value) is not list or not 0 < len(value) <= MAX_REQUEST_MESSAGES:
        return None
    messages = []
    for message in value:
        if type(message) is not dict or any(
            field not in ("role", "content") and item is not None
            for field, item in message.items()
        ):
            return None
        role, content = message.get("role"), message.get("content")
        if type(role) is not str or type(content) is not str:
            return None
        messages.append((role, content))
    return tuple(messages)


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
