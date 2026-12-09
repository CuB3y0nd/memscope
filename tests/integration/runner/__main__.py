"""Verify Runner isolation and cleanup without admitting a live workload."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from runner.worker import run_fixture

FIXTURE = Path(__file__).resolve().with_name("fixture")


def main() -> None:
    """Build the pinned control and exercise completion and deadline handling."""
    os.environ["MEMSCOPE_RUNNER_PROBE_CREDENTIAL"] = "host-only control"
    with TemporaryDirectory(prefix="memscope-runner-image-") as scratch:
        identity = Path(scratch) / "image-id"
        subprocess.run(
            [
                "docker",
                "build",
                "--force-rm",
                "--network",
                "none",
                "--iidfile",
                str(identity),
                str(FIXTURE),
            ],
            check=True,
            timeout=180,
        )
        image = identity.read_text(encoding="utf-8").strip()
        complete = run_fixture(image, "complete")
        if complete.outcome != "completed" or complete.stdout != (
            b"Runner restrictions verified.\nRunner fixture completed.\n"
        ):
            raise RuntimeError(f"Offline Runner completion failed: {complete}")
        overdue = run_fixture(image, "hold")
        if overdue.outcome != "timed_out" or overdue.stdout != (
            b"Runner restrictions verified.\nRunner fixture process tree started.\n"
        ):
            raise RuntimeError(
                f"Offline Runner deadline check failed: {overdue}"
            )
    print(
        "Offline Runner verified completion, deadline, and container cleanup."
    )


if __name__ == "__main__":
    main()
