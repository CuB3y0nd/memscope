"""Own the private native-version publisher for one protected Target."""

import json
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep

from memscope_runner.worker import WORKER


@contextmanager
def protection_socket(
    directory: Path,
    backend_source: str,
    execution_source: str,
    check: dict[str, object],
) -> Iterator[Path]:
    """Start the owner process and pass the child only its read-only socket.

    The worker uses the launcher's database connection. A private directory
    contains the socket for the lifetime of this protected deployment.
    """
    path = directory / "protection.sock"
    if path.exists():
        raise ValueError("The protection socket already exists")
    request = {
        "service": "watch_memory_protection",
        "request": {
            "backend_source": backend_source,
            "execution_source": execution_source,
            "check": check,
            "socket": str(path),
        },
    }
    with subprocess.Popen(
        [WORKER.resolve()],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={"DATABASE_URL": os.environ["DATABASE_URL"]},
    ) as worker:
        try:
            assert worker.stdin is not None
            worker.stdin.write(json.dumps(request).encode())
            worker.stdin.close()
            deadline = monotonic() + 3
            while not path.is_socket():
                if worker.poll() is not None or monotonic() >= deadline:
                    raise RuntimeError("The protection publisher did not start")
                sleep(0.01)
            yield path
        finally:
            worker.terminate()
            try:
                worker.wait(timeout=2)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait()
            path.unlink(missing_ok=True)
