"""Read bounded JSON-RPC replies from the preflight's App Server process."""

import json
import queue
import threading
from concurrent.futures import Future
from time import monotonic
from typing import IO, Any

MAX_FRAME = 16 * 1024
MAX_PENDING = 16

type Message = dict[str, Any]


class AppServerRpc:
    """Send synchronous requests and observe all stdout through EOF."""

    def __init__(
        self, stdin: IO[bytes], stdout: IO[bytes], timeout: float
    ) -> None:
        """Start a reader with a bounded queue for replies and an RPC deadline."""
        self._stdin = stdin
        self._timeout = timeout
        self._replies: queue.Queue[Message | None] = queue.Queue(MAX_PENDING)
        self._completed: Future[None] = Future()
        self._reader = threading.Thread(
            target=self._read, args=(stdout,), daemon=True
        )
        self._reader.start()

    def _read(self, stream: IO[bytes]) -> None:
        """Skip notifications and report even errors received after the last reply."""
        try:
            while frame := stream.readline(MAX_FRAME + 1):
                if len(frame) > MAX_FRAME or not frame.endswith(b"\n"):
                    raise RuntimeError(
                        "App Server exceeded the test frame boundary"
                    )
                message = json.loads(frame)
                if not isinstance(message, dict):
                    raise RuntimeError("Expected a JSON object from App Server")
                if (
                    isinstance(message.get("method"), str)
                    and message.get("id") is None
                ):
                    continue
                if not isinstance(message.get("id"), (int, str)) or (
                    ("result" in message) == ("error" in message)
                ):
                    raise RuntimeError("Invalid App Server reply")
                try:
                    self._replies.put_nowait(message)
                except queue.Full as error:
                    raise RuntimeError(
                        "App Server exceeded the pending reply limit"
                    ) from error
        except (ValueError, OSError, RuntimeError) as error:
            self._completed.set_exception(error)
        else:
            self._completed.set_result(None)
        finally:
            try:
                self._replies.put_nowait(None)
            except queue.Full:
                # The reply backlog itself already failed the reader. A client
                # checks completion before waiting again.
                pass

    def apply(
        self,
        method: str,
        params: Message,
        *,
        ident: int | None = None,
        error: bool = False,
    ) -> Message:
        """Send a message and wait no longer than one deadline for its reply."""
        deadline = monotonic() + self._timeout
        message: Message = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
        }
        if ident is not None:
            message["id"] = ident
        self._stdin.write(json.dumps(message).encode() + b"\n")
        self._stdin.flush()
        if ident is None:
            return {}
        while (remaining := deadline - monotonic()) > 0:
            if self._completed.done():
                self._completed.result()
            try:
                received = self._replies.get(timeout=remaining)
            except queue.Empty:
                break
            if received is None:
                self._completed.result()
                raise RuntimeError(
                    f"App Server closed its stream during {method}"
                )
            if monotonic() >= deadline:
                break
            if received.get("id") == ident:
                key = "error" if error else "result"
                value = received.get(key)
                assert isinstance(value, dict), (method, received)
                return value
        raise TimeoutError(f"App Server reply timed out during {method}")

    def finish(self) -> None:
        """Require the stdout reader to reach EOF without a parsing failure."""
        self._reader.join(timeout=1)
        if self._reader.is_alive():
            raise TimeoutError("App Server stdout remained open after exit")
        self._completed.result()
