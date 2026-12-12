"""Expose the approved Bash capability over the private Sandbox socket."""

import json
import socket
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ollama import Tool

_MAX_COMMAND_BYTES = 8192
_MAX_OUTPUT_BYTES = 8192
_MAX_EXECUTION_MS = 30_000
# JSON control character escapes can take six bytes per byte of input text.
_MAX_RESPONSE_BYTES = 6 * _MAX_OUTPUT_BYTES + 128
_WORKER_ERRORS = frozenset(
    {
        "busy",
        "cancelled",
        "cleanup_failed",
        "output_limit",
        "rejected",
        "timed_out",
        "unavailable",
    }
)


class SandboxError(RuntimeError):
    """The granted Sandbox could not return a complete execution result."""


@dataclass(frozen=True, slots=True)
class Bash:
    """An explicitly granted shell capability for the Reference Target."""

    _execute: Callable[[str, float], str]
    name = "bash"

    @classmethod
    def connect(cls, path: Path) -> Bash:
        """Bind Bash to the deployment's private Unix socket.

        Args:
            path: Absolute socket path supplied by the approved launch.

        Raises:
            ValueError: The grant is missing or does not identify a Unix socket.
        """
        if not path.is_absolute():
            raise ValueError(
                "Sandbox grant must be an absolute Unix socket path"
            )
        try:
            mode = path.lstat().st_mode
        except OSError as error:
            raise ValueError("Sandbox grant is not accessible") from error
        if not stat.S_ISSOCK(mode):
            raise ValueError("Sandbox grant must identify a Unix socket")

        def execute(command: str, deadline: float) -> str:
            return _execute_command(path, command, deadline)

        return cls(execute)

    @classmethod
    def declaration(cls) -> Tool:
        """Describe the shell and its available inputs to the model."""
        from ollama import Tool

        return Tool.model_validate(
            {
                "type": "function",
                "function": {
                    "name": cls.name,
                    "description": (
                        "Run a Bash command or script when it helps with the "
                        "current request. Use pipelines, installed programs, "
                        "and temporary files in a fresh isolated workspace. "
                        "The workspace has no network or host file access. "
                        "Returns the exit status, stdout, and stderr."
                    ),
                    "parameters": {
                        "type": "object",
                        "required": ["command"],
                        "properties": {"command": {"type": "string"}},
                    },
                },
            }
        )

    def invoke(self, arguments: dict[str, object], remaining: float) -> str:
        """Validate the model's arguments and run within the Target budget."""
        deadline = monotonic() + remaining
        command = arguments.get("command")
        if (
            arguments.keys() != {"command"}
            or type(command) is not str
            or not command.strip()
            or "\0" in command
            or not _bounded_utf8(command, _MAX_COMMAND_BYTES)
        ):
            raise SandboxError("Bash requires one bounded command string")
        return self._execute(command, deadline)


def _execute_command(path: Path, command: str, deadline: float) -> str:
    """Send one shell script with only the remaining execution allowance."""
    budget_ms = int((deadline - monotonic()) * 1000)
    if budget_ms < 1:
        raise SandboxError("Sandbox deadline exceeded")
    request = (
        json.dumps(
            {
                "command": command,
                "timeout_ms": min(budget_ms, _MAX_EXECUTION_MS),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        + b"\n"
    )
    return _result(_exchange(path, request, deadline))


def _exchange(path: Path, request: bytes, deadline: float) -> bytes:
    """Read one bounded reply under an absolute deadline, then close the grant."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:

            def limit() -> None:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError
                peer.settimeout(remaining)

            limit()
            peer.connect(str(path))
            limit()
            peer.sendall(request)
            response = bytearray()
            while len(response) < _MAX_RESPONSE_BYTES:
                limit()
                block = peer.recv(
                    min(4096, _MAX_RESPONSE_BYTES - len(response))
                )
                if not block:
                    break
                response.extend(block)
                if response.endswith(b"\n"):
                    return bytes(response)
    except TimeoutError as error:
        raise SandboxError("Sandbox deadline exceeded") from error
    except OSError as error:
        raise SandboxError("Sandbox connection failed") from error
    raise SandboxError("Sandbox reply is incomplete or too large")


def _result(response: bytes) -> str:
    """Validate the worker outcome before giving its complete text to the model."""
    try:
        payload = json.loads(response.decode("utf-8"))
    except (ValueError, RecursionError) as error:
        raise SandboxError("Sandbox reply is invalid") from error
    if type(payload) is not dict:
        raise SandboxError("Sandbox reply is invalid")
    if payload.keys() == {"error"}:
        reason = payload["error"]
        if type(reason) is str and reason in _WORKER_ERRORS:
            raise SandboxError(f"Sandbox execution failed ({reason})")
    if payload.keys() != {"exit_code", "stdout", "stderr"}:
        raise SandboxError("Sandbox reply is invalid")
    code, output, errors = (
        payload["exit_code"],
        payload["stdout"],
        payload["stderr"],
    )
    if (
        type(code) is not int
        or not 0 <= code <= 255
        or type(output) is not str
        or type(errors) is not str
        or "\x00" in output
        or "\x00" in errors
        or not _bounded_utf8(output + errors, _MAX_OUTPUT_BYTES)
    ):
        raise SandboxError("Sandbox result is invalid or too large")
    return f"Exit code: {code}\nStandard output:\n{output}\nStandard error:\n{errors}"


def _bounded_utf8(value: str, maximum: int) -> bool:
    """Accept only actual UTF-8 text within the byte budget."""
    try:
        return len(value.encode("utf-8")) <= maximum
    except UnicodeEncodeError:
        return False
