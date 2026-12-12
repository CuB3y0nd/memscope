"""Serve one Bash capability on a private, attempt-owned Unix socket."""

import argparse
import json
import logging
import os
import select
import signal
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic
from types import FrameType
from typing import Protocol

from memscope_runner.sandbox import (
    MAX_OUTPUT_BYTES,
    MAX_SCRIPT_BYTES,
    MAX_TIMEOUT_SECONDS,
    Sandbox,
    SandboxError,
    SandboxResult,
)

_FRAME_OVERHEAD = 128
_REQUEST_BYTES = 6 * MAX_SCRIPT_BYTES + _FRAME_OVERHEAD
_RESPONSE_BYTES = 6 * MAX_OUTPUT_BYTES + _FRAME_OVERHEAD
_FRAME_SECONDS = 2.0


class Execute(Protocol):
    """A preconfigured executor with one cancellation signal per invocation."""

    def __call__(
        self, script: str, timeout: float, *, cancel: threading.Event
    ) -> SandboxResult:
        """Execute a script within the budget and clean up before returning."""
        ...


def _read_request(peer: socket.socket) -> tuple[str, float] | None:
    """Read one bounded invocation or the non-executing readiness probe."""
    deadline = monotonic() + _FRAME_SECONDS
    frame = bytearray()
    while len(frame) < _REQUEST_BYTES:
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        peer.settimeout(remaining)
        block = peer.recv(_REQUEST_BYTES - len(frame))
        if not block:
            break
        frame.extend(block)
        if b"\n" in block:
            if frame.count(b"\n") != 1 or frame[-1] != 10:
                break
            value = json.loads(frame.decode("utf-8"))
            if value == {"operation": "ready"}:
                return None
            if type(value) is not dict or value.keys() != {
                "command",
                "timeout_ms",
            }:
                break
            command, timeout_ms = value["command"], value["timeout_ms"]
            if (
                type(command) is str
                and 0 < len(command.encode("utf-8")) <= MAX_SCRIPT_BYTES
                and "\x00" not in command
                and type(timeout_ms) is int
                and 0 < timeout_ms <= 1000 * MAX_TIMEOUT_SECONDS
            ):
                return command, timeout_ms / 1000
            break
    raise ValueError("Invalid Sandbox request")


def _send(peer: socket.socket, response: dict[str, object]) -> None:
    """Send only a bounded response, without leaking operator diagnostics."""
    frame = json.dumps(response, separators=(",", ":")).encode("ascii") + b"\n"
    if len(frame) > _RESPONSE_BYTES:
        frame = b'{"error":"output_limit"}\n'
    peer.settimeout(_FRAME_SECONDS)
    peer.sendall(frame)


def serve_request(peer: socket.socket, execute: Execute) -> None:
    """Run one request and cancel it if the connection closes before a reply.

    The caller owns the accepted socket. The connection carries no image,
    account, environment, volume, or network selection. A response is sent
    only after the executor has finished cleanup. The listener closes the
    connection after this function returns.
    """
    try:
        try:
            request = _read_request(peer)
        except ValueError, RecursionError, TimeoutError:
            _send(peer, {"error": "rejected"})
            return
        if request is None:
            _send(peer, {"sandbox": "memscope", "version": 1})
            return
        command, timeout = request
        cancel = threading.Event()
        finished = threading.Event()

        def invoke() -> SandboxResult:
            """Signal completion even when the approved executor fails."""
            try:
                return execute(command, timeout, cancel=cancel)
            finally:
                finished.set()

        disconnected = False
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                pending = pool.submit(invoke)
                while not finished.is_set():
                    readable, _, _ = select.select([peer], [], [], 0.02)
                    if readable:
                        # A closed peer or a second frame ends this invocation.
                        disconnected = True
                        cancel.set()
                        break
                result = pending.result()
            finally:
                cancel.set()
        if disconnected:
            return
        _send(
            peer,
            {
                "exit_code": result.exit_code,
                "stdout": result.stdout,
                "stderr": result.stderr,
            },
        )
    except SandboxError as error:
        if error.code == "cleanup_failed":
            logging.getLogger(__name__).error(
                "Sandbox cleanup failed: %s", error
            )
        try:
            _send(peer, {"error": error.code})
        except OSError:
            pass
    except OSError:
        # The accepted connection can close at any time.
        pass


def serve(socket_path: Path, sandbox: Sandbox) -> None:
    """Publish an owner-only socket after verifying the configured runtime.

    Run one call at a time. Closing the service releases the filesystem
    socket only after any accepted invocation has stopped and cleaned up.
    """
    parent = socket_path.parent.stat()
    if not socket_path.is_absolute() or (
        parent.st_uid != os.getuid() or parent.st_mode & 0o077
    ):
        raise ValueError("Use an absolute socket in an owner-only directory")
    sandbox.check_available()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(socket_path))
        try:
            socket_path.chmod(0o600)
            listener.listen(1)
            while True:
                peer, _ = listener.accept()
                with peer:
                    serve_request(peer, sandbox.run)
        finally:
            socket_path.unlink(missing_ok=True)


def _terminate(_signal: int, _frame: FrameType | None) -> None:
    """Unwind the listener on SIGTERM using the same cleanup as SIGINT."""
    raise KeyboardInterrupt


def main() -> None:
    """Run the trusted host listener for one approved local Sandbox."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socket", required=True, type=Path)
    parser.add_argument("--runsc", required=True, type=Path)
    parser.add_argument("--rootfs", required=True, type=Path)
    parser.add_argument("--cgroup-root", required=True, type=Path)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, _terminate)
    try:
        serve(args.socket, Sandbox(args.runsc, args.rootfs, args.cgroup_root))
    except KeyboardInterrupt:
        pass
    except (OSError, SandboxError, ValueError) as error:
        parser.exit(1, f"Sandbox unavailable: {error}\n")


if __name__ == "__main__":
    main()
