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
from memscope.capture.evidence.fields import (
    MAX_MEMORY_TEXT_BYTES,
    MAX_NATIVE_ID_BYTES,
    MAX_RECALL_HITS,
    MAX_RECALL_QUERY_BYTES,
    bounded_text,
    event_id,
    native_revision,
    native_timestamp,
)
from memscope.capture.evidence.types import (
    CapturedText,
    ExtractionInputs,
    NativeWrite,
    OperationStatus,
    RecallHit,
    valid_capture,
)
from memscope.capture.stream import GapReason, ObservationStream, Slot


@dataclass(frozen=True, slots=True)
class _QueuedBatch:
    """Pair frozen bytes with a position when the batch owns an observation."""

    body: bytes
    slot: Slot | None = None


class Collector:
    """Freeze observations at capture and deliver them on a background thread.

    Call the record methods with fields already materialized by the Target and
    approved for capture. A returned ID acknowledges admission to the queue.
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

    def offer(
        self,
        payload: dict[str, object],
        session: str | None,
        *,
        operation_id: str | None = None,
        run_id: str | None = None,
        authentication: AuthenticationFields | None = None,
    ) -> str | None:
        """Freeze a payload as one event and try to enqueue it without waiting.

        Args:
            payload: Materialized JSON fields already validated by the caller.
            session: Application session identifier, if captured.
            operation_id: Source-local UUID of an observed native operation.
            run_id: Task identity propagated from its entry, when observed.
            authentication: Bounded authentication evidence for a task start.

        Returns:
            The event ID if queued. Returns None and records a gap when
            serialization fails, the batch exceeds 64 KiB, or the queue is full.
        """
        return self._offer(
            payload,
            session,
            operation_id=operation_id,
            run_id=run_id,
            authentication=authentication,
        )

    @property
    def _content_budget(self) -> int:
        """Cap working memory using the deployment's bounded queue capacity."""
        return self._queue.maxsize * CHUNK_BYTES

    def _offer(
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
        """Queue the observation before any separately tracked content chunks."""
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

    def record_write(
        self,
        native_id: str,
        text: str,
        *,
        session_id: str | None = None,
        run_id: str | None = None,
        created_at: object = None,
        updated_at: object = None,
        operation_id: str,
        native_write: NativeWrite | None = None,
        extraction_event_id: str | None = None,
    ) -> str | None:
        """Capture one native write once its commit is confirmed.

        Args:
            native_id: Identity assigned by the memory backend.
            text: Exact captured content, at most 8192 UTF-8 bytes.
            session_id: Session associated with the write, when known.
            run_id: Task propagated at the existing mutation boundary.
            created_at: Backend-reported creation time. A missing or invalid
                timestamp is omitted.
            updated_at: Backend-reported modification time, with the same
                requirements as created_at.
            operation_id: UUID of the observed operation that produced this
                write, independent of session availability.
            native_write: Commit evidence within an authorized isolated scope.
                The registration must match the actual storage incarnation.
            extraction_event_id: Direct extraction observed by a qualified
                native write pipeline using the same source and session.

        Returns:
            The queued event ID, or None when validation or enqueueing fails.
        """
        if (
            not bounded_text(native_id, MAX_NATIVE_ID_BYTES)
            or not bounded_text(text, MAX_MEMORY_TEXT_BYTES)
            or (session_id is not None and not bounded_text(session_id, 128))
            or not event_id(operation_id)
            or (
                native_write is not None
                and not native_revision(native_write, write=True)
            )
            or (
                extraction_event_id is not None
                and (not event_id(extraction_event_id) or session_id is None)
            )
        ):
            self.record_gap(session_id=session_id, run_id=run_id)
            return None
        payload: dict[str, object] = {
            "kind": "mutation",
            "change": "write",
            "native_id": native_id,
            "text": text,
        }
        times: dict[str, str] = {}
        for name, value in (
            ("created_at", created_at),
            ("updated_at", updated_at),
        ):
            if (timestamp := native_timestamp(value)) is not None:
                times[name] = timestamp
        if times:
            payload["native_times"] = times
        if native_write is not None:
            payload["native_write"] = native_write
        if extraction_event_id is not None:
            payload["extraction_event_id"] = extraction_event_id
        return self.offer(
            payload, session_id, operation_id=operation_id, run_id=run_id
        )

    def record_extraction(
        self,
        *,
        operation_id: str,
        session_id: str,
        run_id: str | None = None,
        status: OperationStatus,
        inputs: ExtractionInputs,
        output: CapturedText,
        request: CapturedText | None = None,
    ) -> str | None:
        """Capture an observed extraction at its return or failure boundary.

        Args:
            operation_id: UUID assigned to this native extraction.
            session_id: Session whose messages the backend processed.
            run_id: Task propagated at the existing extraction boundary.
            status: Whether the call returned, failed, or was cancelled.
            inputs: Observed new messages, recent messages, and
                existing memory passed to the extraction.
            output: Captured result fragment or a missing-text status. A failed
                or cancelled call requires a missing-text status.
            request: Exact provider request when the adapter verified capture.
                The request is retained in the operation's own content slots.

        Returns:
            The queued extraction event ID, or None if the evidence could not
            be admitted. Confirmed writes use their own events.
        """
        if (
            not event_id(operation_id)
            or not bounded_text(session_id, 128)
            or status not in ("returned", "failed", "cancelled")
            or (
                status != "returned"
                and output.get("status") in ("available", "truncated")
            )
            or set(inputs)
            != {"new_messages", "recent_messages", "existing_memories"}
            or (request is not None and not valid_capture(request))
            or not all(
                valid_capture(fragment)
                for fragment in (
                    inputs["new_messages"],
                    inputs["recent_messages"],
                    inputs["existing_memories"],
                    output,
                )
            )
        ):
            self.record_gap(session_id=session_id, run_id=run_id)
            return None
        attachments: dict[str, FrozenContent] = {}
        remaining = self._content_budget

        def capture(field: str, fragment: CapturedText) -> CapturedText:
            """Choose inline or attached storage for this observed fragment."""
            nonlocal remaining
            text = fragment.get("text")
            if type(text) is not str:
                return fragment
            try:
                if (
                    len(text) <= 4096
                    and "\0" not in text
                    and len(text.encode()) <= 4096
                    and len(json.dumps(text, ensure_ascii=False).encode())
                    <= CHUNK_BYTES
                ):
                    return fragment
                frozen = FrozenContent.text(text, remaining)
            except UnicodeEncodeError:
                return {"status": "unavailable"}
            if not frozen.body:
                return {"status": "truncated", "text": ""}
            remaining -= len(frozen.body)
            attachments[field] = FrozenContent(
                frozen.body,
                frozen.complete and fragment["status"] == "available",
            )
            return {"status": "not_captured"}

        # Give the exact source evidence the budget before optional previews.
        request_capture = capture("model_request", request) if request else None
        captured: ExtractionInputs = {
            "new_messages": capture(
                "extraction_new_messages", inputs["new_messages"]
            ),
            "recent_messages": capture(
                "extraction_recent_messages", inputs["recent_messages"]
            ),
            "existing_memories": capture(
                "extraction_existing_memories", inputs["existing_memories"]
            ),
        }
        if request_capture is not None:
            captured["request"] = request_capture
        response = capture("extraction_response", output)
        return self._offer(
            {
                "kind": "operation",
                "name": "extract",
                "status": status,
                "inputs": captured,
                "output": response,
            },
            session_id,
            operation_id=operation_id,
            run_id=run_id,
            content=attachments,
        )

    def record_deletion(
        self,
        native_id: str,
        *,
        operation_id: str,
        session_id: str | None = None,
        run_id: str | None = None,
    ) -> str | None:
        """Capture a confirmed deletion of one native record.

        Args:
            native_id: Identity of the record that the backend deleted.
            operation_id: ID of the original native call.
            session_id: Session associated with the deletion, if available.
            run_id: Task propagated at the existing deletion boundary.

        Returns:
            The queued event ID, or None on validation or enqueueing failure.
            The Journal uses the native identity to find its retained history.
        """
        if (
            not event_id(operation_id)
            or not bounded_text(native_id, MAX_NATIVE_ID_BYTES)
            or (session_id is not None and not bounded_text(session_id, 128))
        ):
            self.record_gap(session_id=session_id, run_id=run_id)
            return None
        return self.offer(
            {
                "kind": "mutation",
                "change": "delete",
                "native_id": native_id,
                "text": None,
            },
            session_id,
            operation_id=operation_id,
            run_id=run_id,
        )

    def record_recall(
        self,
        query: str,
        hits: list[RecallHit] | tuple[RecallHit, ...],
        *,
        operation_id: str,
        session_id: str | None = None,
        run_id: str | None = None,
    ) -> str | None:
        """Capture the original native recall positions, including duplicates.

        Args:
            query: Actual materialized search input, up to 4096 UTF-8 bytes.
            hits: Up to 20 returned hits in native order. Include a revision
                only when the original search provided qualified evidence.
            operation_id: Source-local UUID assigned to this actual search.
            session_id: Session associated with the search, when known.
            run_id: Trusted task UUID when the search belonged to a run.

        Returns:
            The queued event ID for linking the actual context, or None if the
            evidence could not be admitted.
        """
        if (
            not event_id(operation_id)
            or not bounded_text(query, MAX_RECALL_QUERY_BYTES)
            or (session_id is not None and not bounded_text(session_id, 128))
            or (run_id is not None and not event_id(run_id))
            or (type(hits) is not list and type(hits) is not tuple)
            or len(hits) > MAX_RECALL_HITS
        ):
            self.record_gap(session_id=session_id, run_id=run_id)
            return None
        captured: list[RecallHit] = []
        for hit in hits:
            if type(hit) is not dict or set(hit) != {
                "native_id",
                "text",
                "native_revision",
            }:
                self.record_gap(session_id=session_id, run_id=run_id)
                return None
            native_id = hit.get("native_id")
            text = hit.get("text")
            revision = hit.get("native_revision")
            if (
                native_id is None
                or not bounded_text(native_id, MAX_NATIVE_ID_BYTES)
                or text is None
                or not bounded_text(text, MAX_MEMORY_TEXT_BYTES)
                or (revision is not None and not native_revision(revision))
            ):
                self.record_gap(session_id=session_id, run_id=run_id)
                return None
            captured.append(
                {
                    "native_id": native_id,
                    "text": text,
                    "native_revision": revision,
                }
            )
        payload: dict[str, object] = {
            "kind": "retrieval",
            "query": query,
            "hits": captured,
        }
        return self.offer(
            payload, session_id, operation_id=operation_id, run_id=run_id
        )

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
