"""Exercise the Target's explicitly granted Unix Sandbox connection."""

import json
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

import pytest
from replay.model.sandbox import SandboxError, sandbox_tool


@pytest.fixture(autouse=True)
def local_client_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the Ollama package's import independent of host proxies."""
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")


@contextmanager
def sandbox_endpoint(
    response: bytes | None,
) -> Iterator[tuple[Path, list[dict[str, object]]]]:
    """Return one known response over an actual Unix socket."""
    requests: list[dict[str, object]] = []
    with TemporaryDirectory(prefix="memscope-sandbox-test-") as directory:
        address = Path(directory) / "sandbox.sock"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(address))
            server.listen(1)
            server.settimeout(1)

            def respond() -> None:
                with server.accept()[0] as peer, peer.makefile("rb") as stream:
                    peer.settimeout(1)
                    requests.append(json.loads(stream.readline()))
                    if response is None:
                        assert stream.read(1) == b""
                    else:
                        peer.sendall(response)

            thread = Thread(target=respond)
            thread.start()
            try:
                yield address, requests
            finally:
                thread.join(2)
                assert not thread.is_alive()


def test_granted_bash_forwards_only_command_and_budget() -> None:
    """Return the real nonzero exit and exact text from the granted worker."""
    with sandbox_endpoint(
        b'{"exit_code":5,"stdout":"first\\n","stderr":"second\\n"}\n'
    ) as (path, requests):
        tool = sandbox_tool(path)
        result = tool.invoke({"command": "printf 'first\\n'; exit 5"}, 0.5)

    [request] = requests
    assert tool.name == "bash"
    assert request.keys() == {"command", "timeout_ms"}
    assert request["command"] == "printf 'first\\n'; exit 5"
    assert isinstance(request["timeout_ms"], int)
    assert 0 < request["timeout_ms"] <= 500
    assert result == (
        "Exit code: 5\nStandard output:\nfirst\n\nStandard error:\nsecond\n"
    )


def test_target_deadline_closes_an_unresponsive_sandbox() -> None:
    """Fail the tool call within its remaining budget and release the stream."""
    with sandbox_endpoint(None) as (path, requests):
        tool = sandbox_tool(path)
        start = monotonic()
        with pytest.raises(SandboxError, match="deadline"):
            tool.invoke({"command": "printf '42'"}, 0.1)
        assert monotonic() - start < 1

    [request] = requests
    assert isinstance(request["timeout_ms"], int)
    assert 0 < request["timeout_ms"] <= 100


def test_target_clamps_a_large_bash_budget_to_the_worker_cap() -> None:
    """Forward the shared per-command maximum when the Target has more time."""
    with sandbox_endpoint(b'{"exit_code":0,"stdout":"42","stderr":""}\n') as (
        path,
        requests,
    ):
        assert "42" in sandbox_tool(path).invoke({"command": "printf '42'"}, 75)

    [request] = requests
    assert request["timeout_ms"] == 30_000


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (b'{"error":"busy"}\n', "busy"),
        (b'{"error":"cleanup_failed"}\n', "cleanup_failed"),
        (b'{"error":"unknown"}\n', "invalid"),
        (b'{"exit_code":true,"stdout":"","stderr":""}\n', "invalid"),
        (b'{"exit_code":0,"stdout":""', "incomplete"),
        (b'{"exit_code":0,"stdout":"\xff","stderr":""}\n', "invalid"),
        (b'{"exit_code":0,"stdout":"\\u0000","stderr":""}\n', "invalid"),
        (
            json.dumps(
                {"exit_code": 0, "stdout": "é" * 4097, "stderr": ""}
            ).encode()
            + b"\n",
            "too large",
        ),
    ],
)
def test_invalid_or_failed_sandbox_reply_is_not_a_tool_result(
    response: bytes, reason: str
) -> None:
    """Reject invalid responses and expose only declared worker failures."""
    with sandbox_endpoint(response) as (path, requests):
        tool = sandbox_tool(path)
        with pytest.raises(SandboxError, match=reason):
            tool.invoke({"command": "printf '42'"}, 0.5)
    assert len(requests) == 1


def test_model_cannot_expand_granted_sandbox_authority() -> None:
    """Validate command shape and UTF-8 bounds before any socket request."""
    with TemporaryDirectory(prefix="memscope-sandbox-test-") as directory:
        path = Path(directory) / "sandbox.sock"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(path))
            server.listen(1)
            server.setblocking(False)
            tool = sandbox_tool(path)
            invalid: tuple[dict[str, object], ...] = (
                {"command": "printf '42'", "timeout_ms": 10_000},
                {"command": "é" * 4097},
                {"command": "echo\0value"},
            )
            for arguments in invalid:
                with pytest.raises(SandboxError, match="bounded command"):
                    tool.invoke(arguments, 0.5)
            with pytest.raises(BlockingIOError):
                server.accept()


def test_invalid_explicit_grant_does_not_declare_bash(tmp_path: Path) -> None:
    """Refuse startup when the explicit capability is missing or a regular file."""
    with pytest.raises(ValueError, match="not accessible"):
        sandbox_tool(tmp_path / "missing.sock")
    file = tmp_path / "ordinary.txt"
    file.touch()
    with pytest.raises(ValueError, match="Unix socket"):
        sandbox_tool(file)
