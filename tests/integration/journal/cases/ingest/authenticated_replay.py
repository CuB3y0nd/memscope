"""Run the same public input with and without a real authenticated task entry."""

import os
import socket
import struct
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from memscope import CaptureConfig, TaskAuthentication
from transport.http import BASE_URL, READ_TOKEN, request

from benchmarks.inputs.prepared import read_workload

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


def replay(prepared: Path) -> None:
    """Verify both task starts and their actual Mem0 and model evidence."""
    history, task = read_workload(prepared)
    config = replace(CaptureConfig.load(), journal_url=BASE_URL)
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        os.environ["MEM0_DIR"] = str(root / "mem0")
        from run import run  # Import after selecting a disposable Mem0 home.

        for label in ("file", "socket"):
            backend, execution = config.connect()
            try:
                authentication = (
                    authenticated_caller(root) if label == "socket" else None
                )
                trace = run(
                    backend,
                    execution,
                    root / f"{label}.sqlite",
                    task,
                    history,
                    capture_config=config,
                    authentication=authentication,
                )
            finally:
                backend_drained = backend.close()
                execution_drained = execution.close()
            assert backend_drained and execution_drained

            path = f"runs/{config.execution.id}/{trace['run_id']}"
            evidence = request(path, token=READ_TOKEN)
            start = evidence["start"]
            assert start["input"]["text"] == task.question
            event = request(
                f"events/{config.execution.id}/{start['event_id']}?include_runs=true",
                token=READ_TOKEN,
            )["observation"]
            if authentication is not None:
                expected = {
                    "principal": {
                        "issuer": "local-entry",
                        "subject": "local-operator",
                    },
                    "method": "unix_peer_credentials",
                }
                assert (
                    start["authentication"]
                    == event["authentication"]
                    == expected
                )
            else:
                assert (
                    "authentication" not in start
                    and "authentication" not in event
                )
            recall = request(
                f"events/{config.backend.id}/{trace['retrieval_event_id']}",
                token=READ_TOKEN,
            )["observation"]
            assert recall["payload"]["run_id"] == trace["run_id"]
            assert recall["payload"]["hits"]
            assert evidence["context"]["fragment"]
            origin = evidence["context"]["retrieval"]
            assert origin["event_id"] == trace["retrieval_event_id"]
            assert origin["version_id"]
            assert evidence["result"]["outcome"] == "completed"
            print(
                f"{label}: {len(recall['payload']['hits'])} native recall hits, "
                f"task authentication {'recorded' if authentication else 'unknown'}."
            )
            print(f"Workbench: {BASE_URL}/#/{path}")


if __name__ == "__main__":
    replay(Path(sys.argv[1]))
