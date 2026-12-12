"""Verify the private capability's framing, errors and peer cancellation."""

import json
import socket
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from memscope_runner.sandbox import SandboxResult
from memscope_runner.sandbox.serve import serve_request


def test_returns_exact_bounded_process_result() -> None:
    """One approved request preserves its stdout, stderr and exit status."""
    output = "可信\n" * 700

    def run(
        script: str, timeout: float, *, cancel: threading.Event
    ) -> SandboxResult:
        assert script == "printf demo"
        assert 0 < timeout <= 2
        assert not cancel.is_set()
        return SandboxResult(exit_code=3, stdout=output, stderr="detail\n")

    with _connections() as (client, server, pool):
        pending = pool.submit(serve_request, server, run)
        client.sendall(b'{"command":"printf demo","timeout_ms":2000}\n')
        with client.makefile("rb") as stream:
            assert json.loads(stream.readline()) == {
                "exit_code": 3,
                "stdout": output,
                "stderr": "detail\n",
            }
        pending.result(timeout=2)


def test_rejects_authority_override_without_executing() -> None:
    """A request cannot choose an image, runtime or execution environment."""

    def run(
        script: str, timeout: float, *, cancel: threading.Event
    ) -> SandboxResult:
        raise AssertionError("Invalid request reached the Sandbox")

    with _connections() as (client, server, pool):
        pending = pool.submit(serve_request, server, run)
        client.sendall(b'{"command":"true","timeout_ms":2000,"image":"x"}\n')
        with client.makefile("rb") as stream:
            assert json.loads(stream.readline()) == {"error": "rejected"}
        pending.result(timeout=2)


def test_readiness_does_not_execute_a_command() -> None:
    """The launcher can distinguish this capability without tool execution."""

    def run(
        script: str, timeout: float, *, cancel: threading.Event
    ) -> SandboxResult:
        raise AssertionError("Readiness reached the Sandbox executor")

    with _connections() as (client, server, pool):
        pending = pool.submit(serve_request, server, run)
        client.sendall(b'{"operation":"ready"}\n')
        with client.makefile("rb") as stream:
            assert json.loads(stream.readline()) == {
                "sandbox": "memscope",
                "version": 1,
            }
        pending.result(timeout=2)


def test_closed_connection_cancels_and_waits_for_cleanup() -> None:
    """After disconnect, the listener waits for the executor to clean up."""
    started = threading.Event()
    cleaned = threading.Event()

    def run(
        script: str, timeout: float, *, cancel: threading.Event
    ) -> SandboxResult:
        started.set()
        assert cancel.wait(1)
        cleaned.set()
        return SandboxResult(exit_code=0, stdout="", stderr="")

    with _connections() as (client, server, pool):
        pending = pool.submit(serve_request, server, run)
        client.sendall(b'{"command":"sleep 1","timeout_ms":2000}\n')
        assert started.wait(1)
        client.close()
        pending.result(timeout=2)
        assert cleaned.is_set()


@contextmanager
def _connections() -> Iterator[
    tuple[socket.socket, socket.socket, ThreadPoolExecutor]
]:
    """Set up two connected sockets with bounded test reads."""
    client, server = socket.socketpair()
    with client, server, ThreadPoolExecutor(max_workers=1) as pool:
        client.settimeout(2)
        yield client, server, pool
