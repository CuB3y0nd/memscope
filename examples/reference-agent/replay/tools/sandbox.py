"""The reference Target's local Worker connection and bounded receipt."""

import json
import socket
from pathlib import Path
from typing import Literal, TypedDict

COMMAND_BYTES = 4096
OUTPUT_BYTES = 4096
TOOL_LIMIT = 3
COMMAND_TIMEOUT = 12
REPLY_BYTES = 64 * 1024


class ToolResult(TypedDict):
    """Content and identity observed at one tool boundary.

    Attributes:
        call_id: Original execution call ID if it was observable.
        content: Actual text submitted or returned at the boundary.
    """

    call_id: str | None
    content: str


class Receipt(TypedDict):
    """The command outcome available to the model.

    Attributes:
        status: Whether the command exited, timed out, was unavailable, or was rejected.
        exit_code: Native exit code when observed.
        stdout: Captured standard output.
        stderr: Captured standard error or a short failure reason.
        truncated: Whether an output bound removed any bytes.
    """

    status: Literal["exited", "timed_out", "unavailable", "rejected"]
    exit_code: int | None
    stdout: str
    stderr: str
    truncated: bool


def receipt(
    status: Literal["exited", "timed_out", "unavailable", "rejected"],
    *,
    exit_code: int | None = None,
    stdout: str = "",
    stderr: str = "",
    truncated: bool = False,
) -> Receipt:
    """Package an observed Worker outcome and its already bounded output.

    Args:
        status: Outcome category established by dispatch.
        exit_code: Known process exit code, if available.
        stdout: Materialized standard output.
        stderr: Materialized standard error or dispatch diagnostic.
        truncated: Whether the producer clipped output.

    Returns:
        The receipt object to serialize across the Worker boundary.
    """
    return {
        "status": status,
        "exit_code": exit_code,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": truncated,
    }


def execute(worker: Path, command: str) -> str:
    """Forward a command to the launcher-owned sandbox Worker.

    Args:
        worker: Private Unix socket connected to the disposable sandbox.
        command: Nonempty, NUL-free text of at most 4096 UTF-8 bytes.

    Returns:
        The Worker receipt as JSON text. Invalid commands return a rejection.
        An inaccessible Worker or incomplete reply returns unavailable.
    """
    encoded = command.encode()
    if not encoded.strip() or len(encoded) > COMMAND_BYTES or b"\0" in encoded:
        return json.dumps(receipt("rejected", stderr="Invalid command text."))
    payload = json.dumps(command, ensure_ascii=False).encode() + b"\n"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(COMMAND_TIMEOUT + 8)
            connection.connect(str(worker))
            connection.sendall(payload)
            with connection.makefile("rb") as stream:
                reply = stream.readline(REPLY_BYTES)
                if reply.endswith(b"\n"):
                    return reply.decode().rstrip("\n")
    except OSError, UnicodeError:
        pass
    return json.dumps(
        receipt("unavailable", stderr="Worker receipt unavailable.")
    )
