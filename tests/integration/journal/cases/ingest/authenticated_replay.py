"""Run the same public input with and without a real authenticated task entry."""

import os
import socket
import struct
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from memscope import MemScope, TaskAuthentication
from transport.http import EXECUTION_SOURCE, READ_TOKEN, request
from transport.sdk import sdk_configuration

_CLIENT = """\
import socket
import sys

with socket.socket(socket.AF_UNIX) as client:
    client.connect(sys.argv[1])
    client.sendall(b"caller-claimed-administrator")
"""


def authenticated_caller(directory: Path) -> TaskAuthentication:
    """Authenticate a local client at accept and map its UID to a test subject.

    The kernel supplies the peer credentials for the connected client. The
    private test socket admits only the expected UID. The client's payload
    deliberately contains a different, self-claimed identity.
    """
    path = directory / "task.sock"
    credentials = struct.Struct("3i")
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        path.chmod(0o600)
        listener.listen(1)
        listener.settimeout(5)
        with subprocess.Popen(
            [sys.executable, "-c", _CLIENT, str(path)]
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


def verify() -> None:
    """Verify that the SDK records only the caller admitted by the socket."""
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        with sdk_configuration(root):
            sdk = MemScope()
            try:
                authentication = authenticated_caller(root)
                for principal in (None, authentication):
                    with sdk.task(
                        input="Read the current task", principal=principal
                    ) as scope:
                        scope.record_result({"accepted": True})
                    assert scope.run_id
                    if principal is None:
                        anonymous = scope.run_id
                    else:
                        admitted = scope.run_id
            finally:
                report = sdk.finish()[EXECUTION_SOURCE]
            assert report is not None and report.delivery == "drained"

    anonymous_run = request(
        f"runs/{EXECUTION_SOURCE}/{anonymous}", token=READ_TOKEN
    )
    admitted_run = request(
        f"runs/{EXECUTION_SOURCE}/{admitted}", token=READ_TOKEN
    )
    assert anonymous_run["session_id"] is admitted_run["session_id"] is None
    assert "authentication" not in anonymous_run["start"]
    assert admitted_run["start"]["authentication"] == {
        "principal": {"issuer": "local-entry", "subject": "local-operator"},
        "method": "unix_peer_credentials",
    }
    assert admitted_run["result"]["output"] == {"accepted": True}
    print(
        "SDK task entry passed actual peer credentials and anonymous controls."
    )


if __name__ == "__main__":
    verify()
