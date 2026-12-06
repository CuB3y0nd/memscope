"""Bounded background delivery for replay observations."""

import json
import threading
import urllib.request
import uuid
from collections.abc import Callable
from queue import Empty, Full, Queue


class Collector:
    """Freeze observations at capture and retry delivery away from the caller."""

    def __init__(self, send: Callable[[bytes], bool], capacity: int = 32) -> None:
        """Start a delivery worker with a bounded capture queue."""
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
                self._lost()
                return None
            self._queue.put_nowait(batch)
        except Full, ValueError, TypeError:
            self._lost()
            return None
        return identity

    def close(self, timeout: float = 12) -> bool:
        """Drain within the exit budget and report whether any evidence remains unsent."""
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

    def _lost(self) -> None:
        with self._lock:
            self._dropped += 1

    def _retry(self, event: bytes) -> bool:
        for _ in range(3):
            try:
                if self._send(event):
                    return True
            except OSError:
                pass
            self._closing.wait(0.3)
        return False

    def _deliver(self) -> None:
        gap: tuple[int, bytes] | None = None
        while True:
            try:
                event = self._queue.get(timeout=0.25)
            except Empty:
                event = None
            if event is not None and not self._retry(event):
                self._lost()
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
