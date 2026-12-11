"""Describe producer-side delivery at the end of a finite workload."""

from dataclasses import dataclass
from typing import Literal

type DrainOutcome = Literal["drained", "incomplete", "timed_out"]


@dataclass(frozen=True, slots=True)
class ProducerCompletion:
    """Immutable local report for a collector closed by its owning process.

    The producer and epoch identify the latest allocated range. Its decimal
    last position is None if the collector never allocated an observation.
    Earlier epochs, if any, are omitted. The counts cover all epochs of this
    collector: known lost observations, those whose delivery retries expired,
    and those with no settled disposition when the report was taken.

    Delivery describes the bounded drain of queued batches and gap reports.
    A drained producer can have known losses and missing content. Inspect
    committed events, gap reports, and content in the Journal independently.
    """

    producer_id: str
    producer_epoch: str
    last_allocated_sequence: str | None
    earlier_epochs_omitted: bool
    known_lost: int
    unconfirmed: int
    unsettled: int
    delivery: DrainOutcome
