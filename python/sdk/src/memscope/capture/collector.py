"""Freeze observations and drain the bounded delivery queue."""

import json
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from os import getpid
from queue import Empty, Full, Queue

from memscope.capture.completion import DrainOutcome, ProducerCompletion
from memscope.capture.evidence.authentication import AuthenticationFields
from memscope.capture.evidence.content import CHUNK_BYTES, FrozenContent
from memscope.capture.stream import GapReason, ObservationStream, Slot


@dataclass(frozen=True, slots=True)
class _QueuedBatch:
    """Pair frozen bytes with a position when the batch owns an observation."""

    body: bytes
    slot: Slot | None = None


class Collector:
    """Freeze observations at capture and deliver them on a background thread.

    The producer does not know which memory or execution hooks emitted an
    event. It owns the sequence, nonblocking queue and delivery receipts.
    Call close at shutdown to drain pending evidence within a bounded wait.
    Create a collector in each process that captures observations.
    """

    def __init__(
        self, send: Callable[[bytes], bool], capacity: int = 32
    ) -> None:
        """Start a delivery worker with a bounded capture queue.

        Args:
            send: Background callback that accepts a frozen JSON batch and
                returns True when delivery is acknowledged.
            capacity: Maximum number of queued batches and pending gap ranges.

        Raises:
            ValueError: If capacity is less than one.
        """
        if capacity < 1:
            raise ValueError("Capture queue capacity must be positive")
        self._send = send
        self._process_id = getpid()
        self._queue: Queue[_QueuedBatch] = Queue(capacity)
        self._closing = threading.Event()
        self._lock = threading.Lock()
        self._stream = ObservationStream(capacity)
        self._incomplete_delivery = False
        self._thread = threading.Thread(target=self._deliver, daemon=True)
        self._thread.start()

    @property
    def content_budget(self) -> int:
        """Cap working memory using the deployment's bounded queue capacity."""
        return self._queue.maxsize * CHUNK_BYTES

    def offer(
        self,
        payload: dict[str, object],
        session: str | None,
        *,
        operation_id: str | None = None,
        run_id: str | None = None,
        authentication: AuthenticationFields | None = None,
        content: dict[str, FrozenContent] | None = None,
        request_context: dict[str, object] | None = None,
        event_id: str | None = None,
    ) -> str | None:
        """Freeze one observation, then enqueue its content without blocking.

        The caller has validated the payload and propagated the available
        session, run and operation identities. Capture any separately approved
        task authentication and request context on the same owner event.
        Pass an existing event ID only for an identity allocated at capture.

        Returns:
            The queued owner ID, or None if admission failed. The manifest
            records all expected chunks even when some do not fit. A queued
            event alone never proves content delivery or completeness.
        """
        if getpid() != self._process_id:
            return None
        content = content or {}
        with self._lock:
            if self._closing.is_set():
                return None
            slot = self._stream.allocate(session, run_id)
        identity = event_id if event_id is not None else str(uuid.uuid4())
        try:
            batch = self._encode(
                identity,
                slot,
                payload,
                operation_id,
                authentication,
                request_context=request_context,
                manifests=[
                    body.manifest(identity, field)
                    for field, body in content.items()
                ],
            )
        except ValueError, TypeError, RecursionError:
            self._report_gap(slot, "capture_failed")
            return None

        if len(batch) > 64 * 1024:
            self._report_gap(slot, "capture_failed")
            return None
        if not self._enqueue(_QueuedBatch(batch, slot)):
            self._report_gap(slot, "queue_full")
            return None

        for field, body in content.items():
            for packet in body.packets(identity, field):
                if not self._enqueue(_QueuedBatch(packet)):
                    return identity
        return identity

    def _enqueue(self, batch: _QueuedBatch) -> bool:
        """Attempt one nonblocking enqueue while coordinating with shutdown."""
        with self._lock:
            if self._closing.is_set():
                self._incomplete_delivery = True
                return False
            try:
                self._queue.put_nowait(batch)
            except Full:
                return False
        return True

    def record_gap(
        self, *, session_id: str | None = None, run_id: str | None = None
    ) -> None:
        """Report one observation an adapter could not capture.

        Args:
            session_id: Session of the affected observation, when known.
            run_id: Run of the observation, when known within its session.
        """
        if getpid() != self._process_id:
            return
        with self._lock:
            if self._closing.is_set():
                return
            slot = self._stream.allocate(session_id, run_id)
            if not self._stream.report(slot, "capture_failed"):
                self._incomplete_delivery = True

    def _report_gap(self, slot: Slot, reason: GapReason) -> None:
        """Retain an exact range and remember if the report budget ran out."""
        with self._lock:
            closed = (
                self._closing.is_set()
                and reason != "acknowledgement_unconfirmed"
            )
            if not self._stream.report(slot, reason, retain=not closed):
                self._incomplete_delivery = True

    def close(self, timeout: float = 12) -> bool:
        """Signal shutdown and wait for the delivery thread to drain.

        Args:
            timeout: Maximum number of seconds to wait for the worker.

        Returns:
            True when this process owns the worker, the worker finished, all
            gap reports were retained and acknowledged, and no queued batch
            exhausted its delivery retries.
        """
        if getpid() != self._process_id:
            return False
        with self._lock:
            self._closing.set()
        self._thread.join(timeout)
        with self._lock:
            return not self._thread.is_alive() and not self._incomplete_delivery

    def finish(self, timeout: float = 12) -> ProducerCompletion | None:
        """Close a finite collector and return the producer's local summary.

        Call only after the workload and its observation producers have
        stopped. The report is a snapshot of delivery at return. A subsequent
        call may observe additional receipts if this wait timed out.

        Args:
            timeout: Maximum number of seconds to wait for the worker.

        Returns:
            The owning process's producer report, or None if the collector
            was inherited by a different process without a delivery worker.
        """
        if getpid() != self._process_id:
            return None
        self.close(timeout)
        with self._lock:
            delivery: DrainOutcome = "drained"
            if self._thread.is_alive():
                delivery = "timed_out"
            elif self._incomplete_delivery:
                delivery = "incomplete"
            return self._stream.completion(delivery)

    @staticmethod
    def _encode(
        identity: str,
        slot: Slot,
        payload: dict[str, object],
        operation_id: str | None = None,
        authentication: AuthenticationFields | None = None,
        *,
        manifests: list[dict[str, object]] | None = None,
        request_context: dict[str, object] | None = None,
    ) -> bytes:
        """Serialize a batch once so retries reuse the same evidence identity."""
        event: dict[str, object] = {
            "event_id": identity,
            **slot.position.fields(),
            "session_id": slot.session_id,
            "payload": payload,
        }
        if operation_id is not None:
            event["operation_id"] = operation_id
        if slot.run_id is not None:
            event["run_id"] = slot.run_id
        if authentication is not None:
            event["authentication"] = authentication
        if request_context is not None:
            event["request_context"] = request_context
        batch: dict[str, object] = {"schema_version": 1, "events": [event]}
        if manifests:
            batch["contents"] = manifests
        return json.dumps(batch, ensure_ascii=False, allow_nan=False).encode()

    def _retry(self, event: bytes) -> bool:
        """Retry the same bytes within three attempts, including at shutdown."""
        for attempt in range(3):
            if attempt:
                # Keep the retry window while draining at shutdown.
                time.sleep(0.3)
            try:
                if self._send(event):
                    return True
            except Exception:
                # Exporter failures cannot terminate the capture worker.
                pass
        return False

    def _deliver(self) -> None:
        """Drain batches, retaining one frozen gap report through retry."""
        gap_body: bytes | None = None
        while True:
            try:
                batch = self._queue.get(
                    timeout=0 if self._closing.is_set() else 0.25
                )
            except Empty:
                batch = None
            acknowledged = batch is not None and self._retry(batch.body)
            if batch is not None and not acknowledged:
                if batch.slot is not None:
                    self._report_gap(batch.slot, "acknowledgement_unconfirmed")

            with self._lock:
                if batch is not None:
                    if not acknowledged:
                        self._incomplete_delivery = True
                    elif batch.slot is not None:
                        self._stream.acknowledge()
                pending = self._stream.take_gap() if gap_body is None else None
                # A timed out get can race with an enqueue before close.
                drained = self._closing.is_set() and self._queue.empty()
            if pending is not None:
                gap_body = pending.encode()
            if gap_body is not None:
                if self._retry(gap_body):
                    gap_body = None
                elif drained and batch is None:
                    with self._lock:
                        self._incomplete_delivery = True
                    return
            elif drained and batch is None:
                return
