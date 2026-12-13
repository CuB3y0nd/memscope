"""Keep semantic candidates scoped to immutable evidence slots."""

from dataclasses import dataclass
from typing import Literal, TypedDict

from benchmarks.inputs.json_fields import integer, items, record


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


def check_witnesses(response: object, slots: int) -> tuple[str, list[int]]:
    """Validate the method's candidate truth and indices into actual input."""
    decision = record(response)
    if set(decision) != {"verdict", "witnesses"}:
        raise ValueError("Unexpected semantic response fields")
    verdict = decision["verdict"]
    if not isinstance(verdict, str) or verdict not in (
        "supported",
        "unsupported",
        "inconclusive",
    ):
        raise ValueError("Invalid semantic verdict")
    try:
        positions = list(map(integer, items(decision["witnesses"])))
    except ValueError as error:
        raise ValueError("Invalid witness positions") from error
    if (
        len(set(positions)) != len(positions)
        or any(not 0 <= position < slots for position in positions)
        or bool(positions) != (verdict == "supported" and slots > 0)
    ):
        raise ValueError("Invalid witness selection for the semantic verdict")
    return verdict, positions
