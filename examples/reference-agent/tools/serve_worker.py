"""Dispatch one reference Run's commands to its disposable Docker sandbox."""

import argparse
import json
import os
import selectors
import socketserver
import subprocess
from pathlib import Path
from time import monotonic

from replay.tools.sandbox import (
    COMMAND_BYTES,
    COMMAND_TIMEOUT,
    OUTPUT_BYTES,
    TOOL_LIMIT,
    Receipt,
    receipt,
)


def execute(container: str, command: str) -> Receipt:
    """Dispatch one command to the caller's disposable sandbox container.

    Args:
        container: Container created for the current replay.
        command: Validated shell command received over the private socket.

    Returns:
        A receipt carrying bounded stdout and stderr and any confirmed exit
        code. On a timeout, stop the dispatch and remove the container to
        terminate its descendants. Unconfirmed cleanup is unavailable.
    """
    deadline = monotonic() + COMMAND_TIMEOUT
    output: dict[str, bytearray] = {
        "stdout": bytearray(),
        "stderr": bytearray(),
    }
    truncated = False
    status = None
    with subprocess.Popen(
        ["docker", "exec", container, "bash", "-c", command],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        assert process.stdout is not None and process.stderr is not None
        try:
            with selectors.DefaultSelector() as pipes:
                pipes.register(process.stdout, selectors.EVENT_READ, "stdout")
                pipes.register(process.stderr, selectors.EVENT_READ, "stderr")
                while pipes.get_map():
                    ready = pipes.select(max(0.0, deadline - monotonic()))
                    if not ready or monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(
                            process.args, COMMAND_TIMEOUT
                        )
                    for pipe, _ in ready:
                        data = os.read(pipe.fd, 4096)
                        if data:
                            saved = output[pipe.data]
                            remaining = OUTPUT_BYTES - len(saved)
                            saved.extend(data[:remaining])
                            truncated |= len(data) > remaining
                        else:
                            pipes.unregister(pipe.fd)
            status = process.wait(timeout=max(0.0, deadline - monotonic()))
        except subprocess.TimeoutExpired:
            process.kill()
            # Removing the container also stops descendants of the command.
            removal = subprocess.run(
                ["docker", "rm", "--force", container],
                capture_output=True,
                check=False,
                timeout=5,
            )
            if removal.returncode != 0:
                return receipt(
                    "unavailable", stderr="Sandbox cleanup was not confirmed."
                )

    stdout = output["stdout"].decode(errors="replace")
    stderr = output["stderr"].decode(errors="replace")
    if status is None:
        return receipt(
            "timed_out", stdout=stdout, stderr=stderr, truncated=truncated
        )
    # Docker cannot distinguish some client/runtime failures from shell exits.
    if status in {125, 126, 127}:
        return receipt(
            "unavailable", stdout=stdout, stderr=stderr, truncated=truncated
        )
    return receipt(
        "exited",
        exit_code=status,
        stdout=stdout,
        stderr=stderr,
        truncated=truncated,
    )


def serve(path: Path, container: str) -> None:
    """Serve the tool budget for one replay over an owner-only Unix socket.

    Args:
        path: Socket path in the launcher's disposable working directory.
        container: Sandbox already created for this replay.

    A timed-out or unavailable dispatch exhausts the remaining tool budget.
    The launcher owns the lifetime of this server and its socket directory.
    """
    remaining = TOOL_LIMIT

    class Dispatch(socketserver.StreamRequestHandler):
        """Read one bounded request line and return a receipt on the socket."""

        timeout = 2

        def handle(self) -> None:
            nonlocal remaining
            try:
                line = self.rfile.readline(6 * COMMAND_BYTES + 3)
                command = json.loads(line) if line.endswith(b"\n") else None
            except OSError, ValueError:
                return
            if (
                not isinstance(command, str)
                or not command.strip()
                or len(command.encode("utf-8", errors="surrogatepass"))
                > COMMAND_BYTES
                or "\0" in command
            ):
                result = receipt("rejected", stderr="Invalid command text.")
            elif remaining == 0:
                result = receipt(
                    "rejected", stderr="Worker command limit reached."
                )
            else:
                remaining -= 1
                try:
                    result = execute(container, command)
                except OSError, ValueError, subprocess.TimeoutExpired:
                    result = receipt(
                        "unavailable", stderr="Sandbox dispatch failed."
                    )
                if result["status"] in {"timed_out", "unavailable"}:
                    remaining = 0
            self.wfile.write(json.dumps(result).encode() + b"\n")

    with socketserver.UnixStreamServer(str(path), Dispatch) as server:
        path.chmod(0o600)
        server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("socket", type=Path)
    parser.add_argument("container")
    args = parser.parse_args()
    serve(args.socket, args.container)
