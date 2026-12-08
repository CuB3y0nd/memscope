"""Bounded background delivery for observations."""

import json
import re
import threading
import time
import urllib.request
import uuid
from collections.abc import Callable
from datetime import datetime
from queue import Empty, Full, Queue

from .evidence import RecallHit

_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,9})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def _native_timestamp(value: object) -> str | None:
    if type(value) is not str or len(value) > 35 or not _TIMESTAMP.fullmatch(value):
        return None
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return None
    return value


def _bounded_text(value: str, limit: int) -> bool:
    if type(value) is not str or not value or len(value) > limit or "\0" in value:
        return False
    try:
        return len(value.encode()) <= limit
    except UnicodeEncodeError:
        return False


def _event_id(value: str) -> bool:
    if type(value) is not str or len(value) != 36:
        return False
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


class Collector:
    """Freeze observations at capture and retry delivery away from the caller."""

    def __init__(self, send: Callable[[bytes], bool], capacity: int = 32) -> None:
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
    ) -> str | None:
        """Return the frozen event ID when queued, or record a dropped observation."""
        identity = str(uuid.uuid4())
        try:
            batch = self._encode(identity, session, payload)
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
    ) -> str | None:
        """Enqueue a confirmed write from fields already available at its boundary."""
        if (
            not _bounded_text(native_id, 128)
            or not _bounded_text(text, 8192)
            or (session_id is not None and not _bounded_text(session_id, 128))
        ):
            self.record_gap()
            return None
        payload: dict[str, object] = {
            "kind": "mutation",
            "native_id": native_id,
            "text": text,
        }
        times: dict[str, str] = {}
        for name, value in (("created_at", created_at), ("updated_at", updated_at)):
            if (timestamp := _native_timestamp(value)) is not None:
                times[name] = timestamp
        if times:
            payload["native_times"] = times
        return self.offer(payload, session_id)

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
            not _bounded_text(query, 4096)
            or (session_id is not None and not _bounded_text(session_id, 128))
            or (run_id is not None and (session_id is None or not _event_id(run_id)))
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
                or not _bounded_text(native_id, 128)
                or text is None
                or not _bounded_text(text, 8192)
                or (write is not None and not _event_id(write))
            ):
                self.record_gap()
                return None
            captured.append(
                {"native_id": native_id, "text": text, "mutation_event_id": write}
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
    ) -> bytes:
        return json.dumps(
            {
                "schema_version": 1,
                "events": [
                    {"event_id": identity, "session_id": session, "payload": payload}
                ],
            }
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


def http_delivery(base_url: str, token: str) -> Callable[[bytes], bool]:
    """Create a sender that treats only a successful Journal response as acknowledgement."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def send(body: bytes) -> bool:
        request = urllib.request.Request(
            f"{base_url.rstrip('/')}/v1/events",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
        )
        with opener.open(request, timeout=2) as response:
            status: object = response.status
            return isinstance(status, int) and status == 200

    return send
