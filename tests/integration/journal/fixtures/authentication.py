"""Authenticate a controlled task caller at its ordinary Unix socket entry."""

import os
import socket
import struct
import subprocess
import sys
from pathlib import Path

from memscope import TaskAuthentication

_CLIENT = """\
import socket
import sys

with socket.socket(socket.AF_UNIX) as client:
    client.connect(sys.argv[1])
    client.sendall(b"caller-claimed-administrator")
"""


def authenticated_caller(directory: Path) -> TaskAuthentication:
    """Map the expected kernel peer to the fixture's trusted task subject.

    The private listener checks the child's actual UID and PID before returning
    the principal. The caller deliberately sends a different claimed identity.
    """
    path = directory / "task.sock"
    credentials = struct.Struct("3i")
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        path.chmod(0o600)
        listener.listen(1)
        listener.settimeout(5)
        with subprocess.Popen(
            [sys.executable, "-I", "-c", _CLIENT, str(path)]
        ) as client:
            connection, _ = listener.accept()
            with connection:
                connection.settimeout(5)
                peer = connection.getsockopt(
                    socket.SOL_SOCKET, socket.SO_PEERCRED, credentials.size
                )
                pid, uid, _ = credentials.unpack(peer)
                if uid != os.getuid() or pid != client.pid:
                    raise PermissionError("Unexpected task socket peer")
                with connection.makefile("rb") as claims:
                    assert claims.read(64) == b"caller-claimed-administrator"
            assert client.wait(timeout=5) == 0
    return TaskAuthentication(
        "local-entry", "local-operator", "unix_peer_credentials"
    )
