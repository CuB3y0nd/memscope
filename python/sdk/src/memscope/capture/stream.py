"""Assign collector-local positions and retain exact missing ranges."""

import json
import uuid
from collections import deque
from dataclasses import dataclass, replace
from typing import Literal, Self

from memscope.capture.completion import DrainOutcome, ProducerCompletion
from memscope.capture.evidence.fields import bounded_text, event_id

_MAX_SEQUENCE = (1 << 63) - 1
type GapReason = Literal[
    "capture_failed", "queue_full", "acknowledgement_unconfirmed"
]


@dataclass(frozen=True, slots=True)
class Position:
    """Locate one observation attempt within a collector and its epoch."""

    producer_id: str
    epoch: str
    sequence: int

    def fields(self) -> dict[str, str]:
        """Encode an exact position for JSON consumers of any numeric width."""
        return {
            "producer_id": self.producer_id,
            "producer_epoch": self.epoch,
            "sequence": str(self.sequence),
        }


@dataclass(frozen=True, slots=True)
class Slot:
    """Carry known scope alongside a position, including on failed capture."""

    position: Position
    session_id: str | None
    run_id: str | None


@dataclass(frozen=True, slots=True)
class Gap:
    """Identify a consecutive range of equally scoped missing evidence."""

    first: Slot
    last: int
    reason: GapReason

    def extend(self, slot: Slot, reason: GapReason) -> Self | None:
        """Coalesce an adjacent position only when every scope field agrees."""
        if (
            reason == self.reason
            and slot.position.epoch == self.first.position.epoch
            and slot.position.sequence == self.last + 1
            and slot.session_id == self.first.session_id
            and slot.run_id == self.first.run_id
        ):
            return replace(self, last=slot.position.sequence)
        return None

    def encode(self) -> bytes:
        """Freeze the gap identifier and scope once before delivery retries."""
        fields = self.first.position.fields()
        fields["first_sequence"] = fields.pop("sequence")
        fields.update(
            gap_id=str(uuid.uuid4()),
            last_sequence=str(self.last),
            reason=self.reason,
        )
        if self.first.session_id is not None:
            fields["session_id"] = self.first.session_id
        if self.first.run_id is not None:
            fields["run_id"] = self.first.run_id
        return json.dumps(
            {"schema_version": 1, "events": [], "gaps": [fields]},
            ensure_ascii=False,
        ).encode()


class ObservationStream:
    """Provide sequence allocation and bounded exact reporting under one lock.

    The collector synchronizes access. The pending limit excludes the one
    immutable report held by the background delivery worker.
    """

    def __init__(self, capacity: int) -> None:
        """Start a new producer at position zero with no pending reports."""
        self._producer_id = str(uuid.uuid4())
        self._epoch = str(uuid.uuid4())
        self._next = 0
        self._earlier_epochs_omitted = False
        self._allocated = 0
        self._acknowledged = 0
        self._known_lost = 0
        self._unconfirmed = 0
        self._capacity = capacity
        self._pending: deque[Gap] = deque()

    def allocate(self, session_id: str | None, run_id: str | None) -> Slot:
        """Reserve a position even when capture may fail before queue entry."""
        if self._next > _MAX_SEQUENCE:
            self._epoch = str(uuid.uuid4())
            self._next = 0
            self._earlier_epochs_omitted = True
        slot = Slot(
            Position(self._producer_id, self._epoch, self._next),
            session_id,
            run_id,
        )
        self._next += 1
        self._allocated += 1
        return slot

    def acknowledge(self) -> None:
        """Count one successfully acknowledged observation."""
        self._acknowledged += 1

    def report(
        self, slot: Slot, reason: GapReason, *, retain: bool = True
    ) -> bool:
        """Count the loss, retaining its range when delivery can still send it."""
        if reason == "acknowledgement_unconfirmed":
            self._unconfirmed += 1
        else:
            self._known_lost += 1
        if not retain:
            return False
        session = slot.session_id
        run = slot.run_id
        if session is not None and not bounded_text(session, 128):
            slot = replace(slot, session_id=None, run_id=None)
        elif run is not None and not event_id(run):
            slot = replace(slot, run_id=None)

        if self._pending:
            merged = self._pending[-1].extend(slot, reason)
            if merged is not None:
                self._pending[-1] = merged
                return True
        if len(self._pending) == self._capacity:
            return False
        self._pending.append(Gap(slot, slot.position.sequence, reason))
        return True

    def take_gap(self) -> Gap | None:
        """Hand off a range so newer losses cannot change an in-flight report."""
        return self._pending.popleft() if self._pending else None

    def completion(self, delivery: DrainOutcome) -> ProducerCompletion:
        """Summarize the last epoch and retained dispositions of all slots."""
        unsettled = (
            self._allocated
            - self._acknowledged
            - self._known_lost
            - self._unconfirmed
        )
        if unsettled and delivery == "drained":
            delivery = "incomplete"
        return ProducerCompletion(
            producer_id=self._producer_id,
            producer_epoch=self._epoch,
            last_allocated_sequence=str(self._next - 1) if self._next else None,
            earlier_epochs_omitted=self._earlier_epochs_omitted,
            known_lost=self._known_lost,
            unconfirmed=self._unconfirmed,
            unsettled=unsettled,
            delivery=delivery,
        )
