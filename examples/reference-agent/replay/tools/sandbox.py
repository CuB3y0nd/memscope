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
    """Content and identity observed at one tool boundary."""

    call_id: str | None
    content: str


class Receipt(TypedDict):
    """The command outcome available to the model."""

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
    """Build a result with explicit outcome and output limits."""
    return {
        "status": status,
        "exit_code": exit_code,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": truncated,
    }


def execute(worker: Path, command: str) -> str:
    """Send one request to the launcher-owned Worker and return its receipt."""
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
