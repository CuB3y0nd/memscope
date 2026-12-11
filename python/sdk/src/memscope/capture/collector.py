"""Freeze observations and drain the bounded delivery queue."""

import json
import threading
import time
import uuid
from collections.abc import Callable
from queue import Empty, Full, Queue

from memscope.capture.authentication import AuthenticationFields
from memscope.capture.content import CHUNK_BYTES, FrozenContent
from memscope.capture.evidence import (
    CapturedText,
    ExtractionInputs,
    NativeWrite,
    OperationStatus,
    RecallHit,
    valid_capture,
)
from memscope.capture.fields import bounded_text, event_id, native_timestamp


class Collector:
    """Freeze observations at capture and deliver them on a background thread.

    Call the record methods with fields already materialized by the Target and
    approved for capture. A returned ID acknowledges admission to the queue.
    Call close at shutdown to drain pending evidence within a bounded wait.
    """

    def __init__(
        self, send: Callable[[bytes], bool], capacity: int = 32
    ) -> None:
        """Start a delivery worker with a bounded capture queue.

        Args:
            send: Background callback that accepts a frozen JSON batch and
                returns True when delivery is acknowledged.
            capacity: Maximum number of queued batches.

        Raises:
            ValueError: If capacity is less than one.
        """
        if capacity < 1:
            raise ValueError("Capture queue capacity must be positive")
        self._send = send
        self._queue: Queue[tuple[str | None, bytes]] = Queue(capacity)
        self._closing = threading.Event()
        self._lock = threading.Lock()
        self._dropped: dict[str | None, int] = {}
        self._undelivered = 0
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
        incomplete: bool = False,
    ) -> str | None:
        """Queue the event before its contents and count a gap if evidence is lost."""
        content = content or {}
        identity = str(uuid.uuid4())
        try:
            batch = self._encode(
                identity,
                session,
                payload,
                operation_id,
                authentication,
                run_id=run_id,
                manifests=[
                    body.manifest(identity, field)
                    for field, body in content.items()
                ],
            )
            if len(batch) > 64 * 1024:
                self.record_gap(session_id=session)
                return None
            self._queue.put_nowait((session, batch))
        except Full, ValueError, TypeError:
            self.record_gap(session_id=session)
            return None

        try:
            for field, body in content.items():
                for packet in body.packets(identity, field):
                    self._queue.put_nowait((session, packet))
        except Full:
            incomplete = True
        if incomplete:
            self.record_gap(session_id=session)
        return identity

    def record_write(
        self,
        native_id: str,
        text: str,
        *,
        session_id: str | None = None,
        created_at: object = None,
        updated_at: object = None,
        operation_id: str | None = None,
        native_write: NativeWrite | None = None,
    ) -> str | None:
        """Capture one native write once its commit is confirmed.

        Args:
            native_id: Identity assigned by the memory backend.
            text: Exact captured content, at most 8192 UTF-8 bytes.
            session_id: Session associated with the write, when known.
            created_at: Backend-reported creation time. A missing or invalid
                timestamp is omitted.
            updated_at: Backend-reported modification time, with the same
                requirements as created_at.
            operation_id: UUID of the observed operation that produced this
                write, when known. Requires a session ID.
            native_write: Commit evidence within an authorized isolated scope.
                Supply it with the observed operation ID and session.

        Returns:
            The queued event ID, or None when validation or enqueueing fails.
        """
        if (
            not bounded_text(native_id, 128)
            or not bounded_text(text, 8192)
            or (session_id is not None and not bounded_text(session_id, 128))
            or (native_write is not None and operation_id is None)
            or (
                operation_id is not None
                and (session_id is None or not event_id(operation_id))
            )
        ):
            self.record_gap(session_id=session_id)
            return None
        payload: dict[str, object] = {
            "kind": "mutation",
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
        return self.offer(payload, session_id, operation_id=operation_id)

    def record_extraction(
        self,
        *,
        operation_id: str,
        session_id: str,
        status: OperationStatus,
        inputs: ExtractionInputs,
        output: CapturedText,
    ) -> str | None:
        """Capture an observed extraction at its return or failure boundary.

        Args:
            operation_id: UUID assigned to this native extraction.
            session_id: Session whose messages the backend processed.
            status: Whether the call returned, failed, or was cancelled.
            inputs: Observed new messages, recent messages, and
                existing memory passed to the extraction.
            output: Captured result fragment or a missing-text status. A failed
                or cancelled call requires a missing-text status.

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
            self.record_gap(session_id=session_id)
            return None
        attachments: dict[str, FrozenContent] = {}
        remaining = self._content_budget
        incomplete = False

        def capture(field: str, fragment: CapturedText) -> CapturedText:
            """Choose inline or attached storage for this observed fragment."""
            nonlocal remaining, incomplete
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
                incomplete = True
                return {"status": "unavailable"}
            if not frozen.complete:
                incomplete = True
            if not frozen.body:
                return {"status": "truncated", "text": ""}
            remaining -= len(frozen.body)
            attachments[field] = FrozenContent(
                frozen.body,
                frozen.complete and fragment["status"] == "available",
            )
            return {"status": "not_captured"}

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
            content=attachments,
            incomplete=incomplete,
        )

    def record_deletion(
        self, native_id: str, *, session_id: str | None = None
    ) -> str | None:
        """Capture a confirmed deletion of one native record.

        Args:
            native_id: Identity of the record that the backend deleted.
            session_id: Session associated with the deletion, if available.

        Returns:
            The queued event ID, or None on validation or enqueueing failure.
            The Journal uses the native identity to find its retained history.
        """
        if not bounded_text(native_id, 128) or (
            session_id is not None and not bounded_text(session_id, 128)
        ):
            self.record_gap(session_id=session_id)
            return None
        return self.offer(
            {"kind": "mutation", "change": "delete", "native_id": native_id},
            session_id,
        )

    def record_recall(
        self,
        query: str,
        hits: list[RecallHit] | tuple[RecallHit, ...],
        *,
        session_id: str | None = None,
        run_id: str | None = None,
    ) -> str | None:
        """Capture the original native recall positions, including duplicates.

        Args:
            query: Actual materialized search input, up to 4096 UTF-8 bytes.
            hits: Up to 20 returned hits in native order. Supply a write
                reference only when the adapter observed the association.
            session_id: Session associated with the search, when known.
            run_id: Trusted task UUID when the search belonged to a run.
                Requires a session ID.

        Returns:
            The queued event ID for linking the actual context, or None if the
            evidence could not be admitted.
        """
        if (
            not bounded_text(query, 4096)
            or (session_id is not None and not bounded_text(session_id, 128))
            or (
                run_id is not None
                and (session_id is None or not event_id(run_id))
            )
            or (type(hits) is not list and type(hits) is not tuple)
            or len(hits) > 20
        ):
            self.record_gap(session_id=session_id)
            return None
        captured: list[RecallHit] = []
        for hit in hits:
            if type(hit) is not dict:
                self.record_gap(session_id=session_id)
                return None
            native_id = hit.get("native_id")
            text = hit.get("text")
            write = hit.get("mutation_event_id")
            if (
                native_id is None
                or not bounded_text(native_id, 128)
                or text is None
                or not bounded_text(text, 8192)
                or (write is not None and not event_id(write))
            ):
                self.record_gap(session_id=session_id)
                return None
            captured.append(
                {
                    "native_id": native_id,
                    "text": text,
                    "mutation_event_id": write,
                }
            )
        payload: dict[str, object] = {
            "kind": "retrieval",
            "query": query,
            "hits": captured,
        }
        return self.offer(payload, session_id, run_id=run_id)

    def record_gap(self, *, session_id: str | None = None) -> None:
        """Count one observation with missing or unconfirmed evidence.

        Args:
            session_id: Session of the affected observation, when known. The
                worker tracks at most one pending scope per queue slot and
                groups unknown, invalid, and excess scopes at source level.
        """
        if session_id is not None and not bounded_text(session_id, 128):
            session_id = None
        with self._lock:
            scope_limit = self._queue.maxsize + int(None in self._dropped)
            if (
                session_id is not None
                and session_id not in self._dropped
                and len(self._dropped) >= scope_limit
            ):
                session_id = None
            self._dropped[session_id] = self._dropped.get(session_id, 0) + 1

    def close(self, timeout: float = 12) -> bool:
        """Signal shutdown and wait for the delivery thread to drain.

        Args:
            timeout: Maximum number of seconds to wait for the worker.

        Returns:
            True when the worker finished, its gap reports were acknowledged,
            and no queued batch exhausted its delivery retries.
        """
        self._closing.set()
        self._thread.join(timeout)
        with self._lock:
            return (
                not self._thread.is_alive()
                and not self._dropped
                and self._undelivered == 0
            )

    @staticmethod
    def _encode(
        identity: str,
        session: str | None,
        payload: dict[str, object],
        operation_id: str | None = None,
        authentication: AuthenticationFields | None = None,
        *,
        run_id: str | None = None,
        manifests: list[dict[str, object]] | None = None,
    ) -> bytes:
        """Serialize a batch once so retries reuse the same evidence identity."""
        event: dict[str, object] = {
            "event_id": identity,
            "session_id": session,
            "payload": payload,
        }
        if operation_id is not None:
            event["operation_id"] = operation_id
        if run_id is not None:
            event["run_id"] = run_id
        if authentication is not None:
            event["authentication"] = authentication
        batch: dict[str, object] = {"schema_version": 1, "events": [event]}
        if manifests:
            batch["contents"] = manifests
        return json.dumps(batch, ensure_ascii=False).encode()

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
        """Drain queued bytes and retain each gap report until acknowledged.

        Counts may increase while a report is in flight. Acknowledgement
        subtracts only the count already frozen in that report.
        """
        gap: tuple[str | None, int, bytes] | None = None
        while True:
            try:
                event = self._queue.get(
                    timeout=0 if self._closing.is_set() else 0.25
                )
            except Empty:
                event = None
            if event is not None and not self._retry(event[1]):
                self.record_gap(session_id=event[0])
                with self._lock:
                    self._undelivered += 1

            if gap is None:
                with self._lock:
                    pending = next(iter(self._dropped.items()), None)
                if pending is not None:
                    session, dropped = pending
                    gap = (
                        session,
                        dropped,
                        self._encode(
                            str(uuid.uuid4()),
                            session,
                            {
                                "kind": "capture_gap",
                                "dropped": dropped,
                            },
                        ),
                    )
            if gap is not None:
                session, dropped, batch = gap
                if self._retry(batch):
                    with self._lock:
                        remaining = self._dropped.pop(session) - dropped
                        if remaining:
                            self._dropped[session] = remaining
                    gap = None

            if event is None and self._closing.is_set():
                with self._lock:
                    if gap is not None or not self._dropped:
                        return
