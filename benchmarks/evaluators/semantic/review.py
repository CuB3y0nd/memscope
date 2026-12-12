"""Apply a bounded semantic decision to immutable evidence slots."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, TypedDict

from benchmarks.inputs.json_fields import integer, items, record

type SemanticReview = Callable[[str, tuple[str, ...]], object]


class SlotRef(TypedDict):
    """Journal event and zero-based position in the named projection."""

    source_id: str
    event_id: str
    slot: int


@dataclass(frozen=True)
class EvidenceSlot:
    """Actual immutable text, identified independently of any model judgment."""

    source_id: str
    event_id: str
    position: int
    text: str

    def reference(self) -> SlotRef:
        """Return the exact observed reference without the private text."""
        return {
            "source_id": self.source_id,
            "event_id": self.event_id,
            "slot": self.position,
        }


@dataclass(frozen=True)
class Projection:
    """One authorized collection at the declared scope and capture boundary."""

    kind: Literal["writes", "recall", "model_memory"]
    slots: tuple[EvidenceSlot, ...]
    complete: bool


class ReviewResult(TypedDict):
    """Method outcome and exact selected input; not a confirmed fault record."""

    projection: str
    outcome: Literal["supported", "unsupported", "inconclusive"]
    reason: str
    complete: bool
    evidence: list[SlotRef]
    projection_sha256: str
    method_verdict: str | None
    witnesses: list[SlotRef]


def evaluate_projection(
    claim: str, projection: Projection, decide: SemanticReview
) -> ReviewResult:
    """Evaluate one fixed claim with ordered actual texts and validate its witnesses.

    Positive support needs a witness. A decision against a partial collection
    remains inconclusive. A complete empty collection can prove no support
    without a model call. Invalid classifier results raise ValueError.
    """
    slots = projection.slots
    references = [slot.reference() for slot in slots]
    texts = tuple(slot.text for slot in slots)
    fingerprint = hashlib.sha256(
        json.dumps(
            {"claim": claim, "evidence": references, "texts": texts},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    result: ReviewResult = {
        "projection": projection.kind,
        "outcome": "inconclusive",
        "reason": "evidence_incomplete",
        "complete": projection.complete,
        "evidence": references,
        "projection_sha256": fingerprint,
        "witnesses": [],
        "method_verdict": None,
    }
    if not slots:
        if projection.complete:
            result.update(
                outcome="unsupported", reason="complete_empty_collection"
            )
        return result

    response = record(decide(claim, texts))
    if set(response) != {"verdict", "witnesses"}:
        raise ValueError("Unexpected semantic response fields")
    verdict = response["verdict"]
    if verdict not in ("supported", "unsupported", "inconclusive"):
        raise ValueError("Invalid semantic verdict")
    try:
        positions = list(map(integer, items(response["witnesses"])))
    except ValueError as error:
        raise ValueError("Invalid witness positions") from error
    if (
        len(set(positions)) != len(positions)
        or any(not 0 <= position < len(slots) for position in positions)
        or bool(positions) != (verdict == "supported")
    ):
        raise ValueError("Invalid witness selection for the semantic verdict")
    result["method_verdict"] = verdict
    if verdict == "supported":
        result.update(
            outcome="supported",
            reason="model_supported_with_witness",
            witnesses=[references[position] for position in positions],
        )
    elif verdict == "inconclusive":
        result["reason"] = "model_uncertain"
    elif projection.complete:
        result.update(outcome="unsupported", reason="model_found_no_support")
    return result
