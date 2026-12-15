"""Verify the host's approved private compute capability before mounting it."""

import argparse
import json
import os
import socket
import stat
from pathlib import Path
from time import monotonic


def check_sandbox(path: Path) -> None:
    """Require an owner-only socket serving the expected Worker protocol.

    This probe carries no command or authority. It protects the launcher from
    accidentally mounting an unrelated Unix service into the application.
    """
    if not path.is_absolute() or "," in str(path):
        raise ValueError("Expected an absolute private Sandbox socket path")
    address = path.lstat()
    directory = path.parent.stat()
    if (
        not stat.S_ISSOCK(address.st_mode)
        or address.st_uid != os.getuid()
        or address.st_mode & 0o077
        or directory.st_uid != os.getuid()
        or directory.st_mode & 0o077
    ):
        raise ValueError("The Sandbox socket and directory must be owner-only")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(1)
        peer.connect(str(path))
        peer.sendall(b'{"operation":"ready"}\n')
        deadline = monotonic() + 1
        reply = bytearray()
        while len(reply) < 128 and not reply.endswith(b"\n"):
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            peer.settimeout(remaining)
            block = peer.recv(128 - len(reply))
            if not block:
                break
            reply.extend(block)
        if not reply.endswith(b"\n") or json.loads(reply) != {
            "sandbox": "memscope",
            "version": 1,
        }:
            raise ValueError("The configured socket did not identify a Sandbox")


def main() -> None:
    """Check one operator-supplied socket without starting the Target."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("socket", type=Path)
    try:
        check_sandbox(parser.parse_args().socket)
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(2, f"Sandbox preflight failed: {error}\n")


if __name__ == "__main__":
    main()
