"""Inject HTTP delivery faults in front of a disposable Journal."""

import json
import socket
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from typing import Any, Literal

type Fault = Literal["unavailable", "lose_acknowledgement", "forward"]


@dataclass
class Attempt:
    """One submitted batch and the receipt returned by the real Journal, if any."""

    body: bytes
    fault: Fault
    receipts: bytes | None = None


@contextmanager
def delivery_relay(
    journal_url: str,
    choose_fault: Callable[[dict[str, Any], int], Fault],
) -> Iterator[tuple[str, dict[str, list[Attempt]]]]:
    """Relay only ingestion requests and keep the original bytes for comparison.

    Args:
        journal_url: The disposable Journal's loopback origin.
        choose_fault: Select a fault for one submitted event and attempt number.

    Yields:
        The relay's loopback origin and attempts indexed by event or gap ID.
    """
    attempts: dict[str, list[Attempt]] = {}
    lock = Lock()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            # The trial inspects actual receipts and carries no request logs.
            pass

        def do_POST(self) -> None:
            if self.path not in ("/v1/events", "/v1/sdk/connect"):
                self.send_error(404)
                return

            body = self.rfile.read(int(self.headers["Content-Length"]))
            packet = (
                json.loads(body)
                if self.path == "/v1/events"
                else {"events": []}
            )
            events = packet["events"]
            gaps = packet.get("gaps", [])
            with lock:
                attempt = Attempt(body, "forward")
                if events:
                    [event] = events
                    recorded = attempts.setdefault(event["event_id"], [])
                    attempt.fault = choose_fault(event, len(recorded) + 1)
                    recorded.append(attempt)
                for gap in gaps:
                    attempts.setdefault(gap["gap_id"], []).append(attempt)
            if attempt.fault == "unavailable":
                self.send_error(503)
                return

            upstream = urllib.request.Request(
                journal_url + self.path,
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": self.headers["Authorization"],
                },
            )
            try:
                with opener.open(upstream, timeout=2) as response:
                    receipts = response.read()
                    attempt.receipts = receipts
            except urllib.error.HTTPError as error:
                self.send_error(error.code)
                error.close()
                return
            if attempt.fault == "lose_acknowledgement":
                self.connection.shutdown(socket.SHUT_RDWR)
                self.close_connection = True
                return

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(receipts)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}
        )
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", attempts
        finally:
            server.shutdown()
            thread.join()
