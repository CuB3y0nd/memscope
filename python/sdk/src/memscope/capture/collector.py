"""Freeze observations and drain the bounded delivery queue."""

import json
import threading
import time
import uuid
from collections.abc import Callable
from queue import Empty, Full, Queue

from memscope.capture.evidence import (
    CapturedText,
    ExtractionInputs,
    OperationStatus,
    RecallHit,
    valid_capture,
)
from memscope.capture.fields import bounded_text, event_id, native_timestamp


class Collector:
    """Freeze observations at capture and retry delivery away from the caller."""

    def __init__(
        self, send: Callable[[bytes], bool], capacity: int = 32
    ) -> None:
        """Start a delivery worker with a bounded capture queue."""
        if capacity < 1:
            raise ValueError("Capture queue capacity must be positive")
        self._send = send
        self._queue: Queue[bytes] = Queue(capacity)
        self._closing = threading.Event()
        self._lock = threading.Lock()
        self._dropped = 0
        self._undelivered = 0
        self._thread = threading.Thread(target=self._deliver, daemon=True)
        self._thread.start()

    def offer(
        self,
        payload: dict[str, object],
        session: str | None,
        *,
        operation_id: str | None = None,
    ) -> str | None:
        """Return the frozen event ID when queued, or record a dropped observation."""
        identity = str(uuid.uuid4())
        try:
            batch = self._encode(identity, session, payload, operation_id)
            if len(batch) > 64 * 1024:
                self.record_gap()
                return None
            self._queue.put_nowait(batch)
        except Full, ValueError, TypeError:
            self.record_gap()
            return None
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
    ) -> str | None:
        """Enqueue a confirmed write from fields already available at its boundary."""
        if (
            not bounded_text(native_id, 128)
            or not bounded_text(text, 8192)
            or (session_id is not None and not bounded_text(session_id, 128))
            or (
                operation_id is not None
                and (session_id is None or not event_id(operation_id))
            )
        ):
            self.record_gap()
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
        """Enqueue a native extraction and return the captured event ID."""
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
            self.record_gap()
            return None
        return self.offer(
            {
                "kind": "operation",
                "name": "extract",
                "status": status,
                "inputs": inputs,
                "output": output,
            },
            session_id,
            operation_id=operation_id,
        )

    def record_deletion(
        self, native_id: str, *, session_id: str | None = None
    ) -> str | None:
        """Enqueue a confirmed native deletion of one identified record."""
        if not bounded_text(native_id, 128) or (
            session_id is not None and not bounded_text(session_id, 128)
        ):
            self.record_gap()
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
        """Queue a materialized recall in native order and return its event ID."""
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
            self.record_gap()
            return None
        captured: list[RecallHit] = []
        for hit in hits:
            if type(hit) is not dict:
                self.record_gap()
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
                self.record_gap()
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
        if run_id is not None:
            payload["run_id"] = run_id
        return self.offer(payload, session_id)

    def record_gap(self) -> None:
        """Count an observation that could not be captured at its native boundary."""
        with self._lock:
            self._dropped += 1

    def close(self, timeout: float = 12) -> bool:
        """Drain within the exit budget and return whether delivery was acknowledged."""
        self._closing.set()
        self._thread.join(timeout)
        with self._lock:
            return (
                not self._thread.is_alive()
                and self._dropped == 0
                and self._undelivered == 0
            )

    @staticmethod
    def _encode(
        identity: str,
        session: str | None,
        payload: dict[str, object],
        operation_id: str | None = None,
    ) -> bytes:
        event: dict[str, object] = {
            "event_id": identity,
            "session_id": session,
            "payload": payload,
        }
        if operation_id is not None:
            event["operation_id"] = operation_id
        return json.dumps(
            {"schema_version": 1, "events": [event]}, ensure_ascii=False
        ).encode()

    def _retry(self, event: bytes) -> bool:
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
        gap: tuple[int, bytes] | None = None
        while True:
            try:
                event = self._queue.get(timeout=0.25)
            except Empty:
                event = None
            if event is not None and not self._retry(event):
                self.record_gap()
                with self._lock:
                    self._undelivered += 1

            if gap is None:
                with self._lock:
                    dropped = self._dropped
                if dropped:
                    gap = (
                        dropped,
                        self._encode(
                            str(uuid.uuid4()),
                            None,
                            {
                                "kind": "capture_gap",
                                "dropped": dropped,
                            },
                        ),
                    )
            if gap is not None and self._retry(gap[1]):
                with self._lock:
                    self._dropped -= gap[0]
                gap = None

            if event is None and self._closing.is_set():
                return
