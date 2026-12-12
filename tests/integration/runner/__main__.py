"""Verify Runner isolation and cleanup with fixed qualification fixtures."""

import argparse
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from runner.model import verify_model_deadline, verify_model_gateway
from runner.sandbox import verify_sandbox
from runner.worker import run_fixture

FIXTURE = Path(__file__).resolve().with_name("fixture")


def main() -> None:
    """Select an offline, model gateway, or Sandbox qualification."""
    parser = argparse.ArgumentParser(description=__doc__)
    check = parser.add_mutually_exclusive_group()
    check.add_argument("--model", metavar="OLLAMA_PORT", type=int)
    check.add_argument("--model-deadline", action="store_true")
    check.add_argument(
        "--sandbox", nargs=3, metavar=("RUNSC", "ROOTFS", "CGROUP_ROOT")
    )
    args = parser.parse_args()
    if args.model is not None:
        verify_model_gateway(args.model)
        return
    if args.sandbox is not None:
        runsc, rootfs, cgroup_root = map(Path, args.sandbox)
        verify_sandbox(runsc, rootfs, cgroup_root)
        return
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
        if args.model_deadline:
            verify_model_deadline(image)
            return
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
