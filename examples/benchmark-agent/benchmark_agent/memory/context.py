"""Choose the ranked native recall fragments that fit one model request."""

from __future__ import annotations

import json
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path

from benchmark_agent.model.prompt import MEMORY_PREFIX


@dataclass(frozen=True)
class RecallPolicy:
    """Separate native search depth from the amount forwarded to the model."""

    top_k: int = 3
    limit: int = 8
    bytes: int = 4096

    @classmethod
    def parse(cls, raw: object) -> RecallPolicy:
        """Validate the execution profile before the application calls Mem0."""
        if not isinstance(raw, dict) or raw.keys() - {
            "top_k",
            "limit",
            "bytes",
        }:
            raise ValueError(
                "Expected a recall policy with top_k, limit and bytes"
            )
        settings = {}
        defaults = cls()
        for field, maximum in (("top_k", 20), ("limit", 8), ("bytes", 16384)):
            value = raw.get(field, getattr(defaults, field))
            minimum = int(field == "top_k")
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError(
                    f"Recall {field} must be between {minimum} and {maximum}"
                )
            settings[field] = value
        return cls(settings["top_k"], settings["limit"], settings["bytes"])


@dataclass(frozen=True)
class Placement:
    """A submitted memory and its exact original recall index and text span."""

    position: int
    identity: str
    text: str
    span: tuple[int, int]


@dataclass(frozen=True)
class RecordedRecall:
    """Owner-verified recall and submitted slots for one isolated replay."""

    hits: list[dict[str, str]]
    slots: list[int]

    @classmethod
    def read(cls, path: Path) -> RecordedRecall:
        """Read a private capability supplied by the isolated Runner."""
        return cls.parse(json.loads(path.read_bytes()))

    @classmethod
    def parse(cls, value: object) -> RecordedRecall:
        """Validate the retained native results and referenced positions."""
        if (
            not isinstance(value, dict)
            or value.keys() != {"hits", "slots"}
            or not isinstance(hits := value["hits"], list)
            or any(
                not isinstance(hit, dict)
                or hit.keys() != {"native_id", "text"}
                or any(not isinstance(field, str) for field in hit.values())
                for hit in hits
            )
            or not isinstance(slots := value["slots"], list)
            or any(
                type(slot) is not int or not 0 <= slot < len(hits)
                for slot in slots
            )
        ):
            raise ValueError("Invalid recorded recall")
        return cls(hits, slots)

    def includes(self, native_id: str, body: str) -> bool:
        """Identify a record submitted to the model in the retained selection."""
        expected = {"native_id": native_id, "text": body}
        return any(self.hits[slot] == expected for slot in self.slots)

    def assemble(
        self, hits: object, policy: RecallPolicy, *, requires_recall: bool
    ) -> tuple[str, list[Placement]]:
        """Apply the recorded selection only to the same actual native results."""
        results = hits.get("results") if isinstance(hits, dict) else None
        if not isinstance(results, list) or [
            (item.get("id"), item.get("memory"))
            if isinstance(item, dict)
            else None
            for item in results
        ] != [(hit["native_id"], hit["text"]) for hit in self.hits]:
            raise ValueError(
                "The native recall differs from the recorded results"
            )
        content, placements, _ = pack_recorded(
            hits, policy, self.slots, requires_recall=requires_recall
        )
        return content, placements


def pack_recorded(
    hits: object,
    policy: RecallPolicy,
    slots: list[int],
    *,
    requires_recall: bool,
) -> tuple[str, list[Placement], bool]:
    """Rebuild the submitted packet and report whether it was filtered."""
    content, placements = pack(hits, policy)
    positions = [entry.position for entry in placements]
    if slots == positions:
        return content, placements, False
    if slots != [position for position in positions if position in slots] or (
        requires_recall and slots[:1] != positions[:1]
    ):
        raise ValueError("Recorded slots violate the original recall policy")
    content, placements = pack(hits, policy, include=slots)
    return content, placements, True


def assemble_reply(
    hits: object,
    policy: RecallPolicy,
    review_optional: Callable[[object, list[int]], list[int]],
    *,
    requires_recall: bool,
) -> tuple[str, list[Placement]]:
    """Preserve the primary result for a follow-up and review the optional context.

    The first selected result drives the guard for memory-dependent replies.
    Supplementary results remain eligible when the SDK has cleared them.
    A self-contained authored update can proceed without retrieved memory.
    Capture keeps the complete native result and its original positions.
    """
    content, placements = pack(hits, policy)
    if not placements:
        return content, placements
    positions = [entry.position for entry in placements]
    required = positions[:1] if requires_recall else []
    selected = [*required, *review_optional(hits, positions[len(required) :])]
    if selected == positions:
        return content, placements
    return pack(hits, policy, include=selected)


def pack(
    hits: object,
    policy: RecallPolicy,
    *,
    include: Collection[int] | None = None,
) -> tuple[str, list[Placement]]:
    """Forward whole ranked records and retain their native slot identities.

    The UTF-8 budget counts the memory preamble and separators. It is not
    a model token estimate. Stop at the first valid but oversized record
    so a smaller lower-ranked hit cannot jump the queue. Leave malformed
    hits out without renumbering the original positions. An explicit
    selection can keep a subset of the original results.
    """
    content = MEMORY_PREFIX
    used = len(content.encode())
    placements: list[Placement] = []
    results = hits.get("results") if isinstance(hits, dict) else None
    if not isinstance(results, list):
        return "", placements
    for position, hit in enumerate(results[: policy.top_k]):
        if len(placements) >= policy.limit:
            break
        if (include is not None and position not in include) or not isinstance(
            hit, dict
        ):
            continue
        identity, memory = hit.get("id"), hit.get("memory")
        if (
            not isinstance(identity, str)
            or not identity
            or not isinstance(memory, str)
            or not memory
        ):
            continue
        separator = "\n\n" if placements else ""
        size = len(memory.encode())
        # The SDK's per-fragment evidence limit applies before submission.
        if size > 4096 or used + len(separator) + size > policy.bytes:
            break
        start = len(content) + len(separator)
        content += separator + memory
        placements.append(
            Placement(position, identity, memory, (start, len(content)))
        )
        used += len(separator) + size
    return (content if placements else ""), placements
