"""Start one browser-driven walkthrough. No operator input is read on stdin."""

import logging
import os
import signal
import subprocess
import sys
import traceback
from contextlib import ExitStack
from pathlib import Path
from tempfile import mkdtemp
from threading import Event

from benchmarks.inputs.json_fields import record
from benchmarks.repair import SCENARIOS
from benchmarks.runner.image import ROOT
from benchmarks.walkthrough import Stopped
from benchmarks.walkthrough.desk import Desk, serve
from benchmarks.walkthrough.pipeline import Pipeline
from benchmarks.walkthrough.runtime import Deployment, Journal


def _enable(owner: Journal) -> None:
    """Apply the advertised trial allowance once, unless the operator edited it."""
    budget = record(owner.api("operations")["budget"])
    if budget["revision"] == "1" and not budget["allow_credits"]:
        owner.api(
            "operations/budget",
            {**budget, "credit_limit": "5", "allow_credits": True},
        )


def _walk(root: Path) -> None:
    """Own all temporary services until the local operator closes the walkthrough."""
    with ExitStack() as resources:
        deployment = Deployment(root, resources)
        owner = deployment.start()
        desk = Desk(root / "case", owner.url)
        url = resources.enter_context(serve(desk))
        print(
            f"\nOperations desk           {url}\n"
            f"Workbench                 {owner.url}/workbench\n"
            f"Workbench access token    {owner.read_token}\n\n"
            "Choose a simulation in the browser. No terminal decisions.\n"
            "Press Ctrl+C to close both pages and release temporary services.\n",
            flush=True,
        )
        if sys.stdout.isatty() and (
            os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")
        ):
            try:
                subprocess.run(["xdg-open", url], check=False, timeout=8)
            except OSError, subprocess.TimeoutExpired:
                print("Open the operations desk link above.", flush=True)
        desk.ready.wait()
        try:
            _enable(owner)
            Pipeline(deployment, owner, desk.directory, desk.progress).run(
                SCENARIOS[desk.name], controlled=desk.controlled
            )
        except Exception as error:
            # Task groups can wrap a single MCP or billing failure. Only show
            # known explanations. Process errors may include sensitive paths.
            with (root / "failure.log").open("w") as output:
                traceback.print_exc(file=output)
            cause: BaseException = error
            while (
                isinstance(cause, BaseExceptionGroup)
                and len(cause.exceptions) == 1
            ):
                cause = cause.exceptions[0]
            if isinstance(cause, Stopped):
                message = str(cause)
            elif isinstance(cause, (TimeoutError, subprocess.TimeoutExpired)):
                message = "A local step timed out. Check the latest Workbench status and private failure log before retrying."
            else:
                message = "Stopped without retrying. Check Workbench activity and the private failure log."
            desk.progress("stopped", message)
        Event().wait()


def _stop(*_: object) -> None:
    """Unwind owned processes and Compose resources on terminal exit."""
    raise KeyboardInterrupt


def main() -> None:
    """Protect evidence at rest and clean up interrupted runs."""
    os.umask(0o077)
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGHUP, _stop)
    directory = ROOT / "benchmarks/results"
    directory.mkdir(exist_ok=True)
    root = Path(mkdtemp(prefix="walkthrough-", dir=directory))
    logging.basicConfig(
        filename=root / "diagnostics.log", level=logging.WARNING
    )
    print("Local evidence   ", root, flush=True)
    try:
        _walk(root)
    except KeyboardInterrupt:
        print("\nTemporary services closed.", flush=True)


if __name__ == "__main__":
    main()
