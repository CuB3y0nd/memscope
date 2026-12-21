"""Call the independently approved Bash Sandbox over its private socket."""

import asyncio
import json
import stat
from contextlib import suppress
from pathlib import Path

from agents import FunctionTool, function_tool
from memscope.instrumentation.scope import TaskScope

_MAX_COMMAND_BYTES = 8192
_MAX_OUTPUT_BYTES = 8192
_MAX_RESPONSE_BYTES = 6 * _MAX_OUTPUT_BYTES + 128
_MAX_EXECUTION_SECONDS = 30
_MAX_CALLS_PER_TASK = 2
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


class Bash:
    """An explicitly granted shell capability with no local execution path."""

    def __init__(self, path: Path) -> None:
        """Require an accessible, absolute Unix socket from the launcher."""
        try:
            if not path.is_absolute() or not stat.S_ISSOCK(
                path.lstat().st_mode
            ):
                raise ValueError(
                    "Sandbox grant must identify an absolute Unix socket"
                )
        except OSError as error:
            raise ValueError("Sandbox grant is not accessible") from error
        self._path = path

    def tool(self, scope: TaskScope) -> FunctionTool:
        """Expose one task-local native function with an independent call limit."""
        calls = 0

        @function_tool(failure_error_function=None)
        async def bash(command: str) -> str:
            """Run Bash in a fresh, isolated workspace when it helps.

            Pipelines, installed programs, and temporary files are available
            without network or host file access. Returns the exit code,
            stdout, and stderr.

            Args:
                command: The Bash command or script to execute.
            """
            nonlocal calls
            if calls >= _MAX_CALLS_PER_TASK:
                raise SandboxError("Bash call limit exceeded")
            calls += 1
            arguments: dict[str, object] = {"command": command}
            try:
                output = await self.invoke(command)
            except asyncio.CancelledError:
                scope.record_tool(
                    "bash", arguments=arguments, result=None, status="cancelled"
                )
                raise
            except Exception:
                scope.record_tool(
                    "bash", arguments=arguments, result=None, status="failed"
                )
                raise
            scope.record_tool("bash", arguments=arguments, result=output)
            return output

        return bash

    async def invoke(self, command: str) -> str:
        """Send one bounded command and close its connection on cancellation."""
        if (
            not command.strip()
            or "\0" in command
            or not _bounded_utf8(command, _MAX_COMMAND_BYTES)
        ):
            raise SandboxError("Bash requires one bounded command string")
        frame = (
            json.dumps(
                {
                    "command": command,
                    "timeout_ms": _MAX_EXECUTION_SECONDS * 1000,
                },
                ensure_ascii=False,
            ).encode()
            + b"\n"
        )
        try:
            async with asyncio.timeout(_MAX_EXECUTION_SECONDS + 1):
                reader, writer = await asyncio.open_unix_connection(
                    self._path, limit=_MAX_RESPONSE_BYTES
                )
                try:
                    writer.write(frame)
                    await writer.drain()
                    response = await reader.readuntil()
                finally:
                    writer.close()
                    with suppress(OSError):
                        await writer.wait_closed()
        except TimeoutError as error:
            raise SandboxError("Sandbox deadline exceeded") from error
        except (
            OSError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
        ) as error:
            raise SandboxError("Sandbox response is unavailable") from error
        return _result(response)


class RecordedBash(Bash):
    """Return only complete results from this task's ordered tool recording."""

    def __init__(self, path: Path) -> None:
        """Load the owner-mounted data without opening an execution socket."""
        with path.open("rb") as stream:
            raw = stream.read(2 * _MAX_RESPONSE_BYTES + 1)
        if len(raw) > 2 * _MAX_RESPONSE_BYTES:
            raise ValueError("The Bash recording exceeds the replay budget")
        document = json.loads(raw)
        calls = document.get("calls") if isinstance(document, dict) else None
        if (
            not isinstance(calls, list)
            or len(calls) > _MAX_CALLS_PER_TASK
            or any(
                not isinstance(call, dict)
                or call.keys() != {"command", "output"}
                or not isinstance(call["command"], str)
                or not isinstance(call["output"], str)
                or not _bounded_utf8(call["command"], _MAX_COMMAND_BYTES)
                or not _bounded_utf8(call["output"], _MAX_OUTPUT_BYTES + 128)
                for call in calls
            )
        ):
            raise ValueError("The Bash recording is invalid")
        self._calls: list[dict[str, str]] = calls
        self._next = 0
        self._diverged = False

    async def invoke(self, command: str) -> str:
        """Supply the exact original output without executing the command."""
        if (
            self._diverged
            or self._next >= len(self._calls)
            or self._calls[self._next]["command"] != command
        ):
            self._diverged = True
            raise SandboxError("The tool call differs from the recording")
        output = self._calls[self._next]["output"]
        self._next += 1
        return output

    def finish(self) -> None:
        """Reject an incomplete or diverged tool sequence."""
        if self._diverged or self._next != len(self._calls):
            raise SandboxError("The recorded tool sequence was not reproduced")


def _result(response: bytes) -> str:
    """Validate the worker reply before exposing its complete text to the model."""
    try:
        payload = json.loads(response)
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
        payload[key] for key in ("exit_code", "stdout", "stderr")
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
    """Accept only text within the encoded byte budget."""
    try:
        return len(value.encode()) <= maximum
    except UnicodeError:
        return False
