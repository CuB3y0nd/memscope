"""Start one browser-driven walkthrough. No operator input is read on stdin."""

import logging
import os
import signal
import stat
import subprocess
import sys
import traceback
from contextlib import ExitStack
from pathlib import Path
from tempfile import mkdtemp
from threading import Event, Thread

from benchmarks.evaluators.journal import dispatch
from benchmarks.evaluators.providers.codex import account_environment
from benchmarks.inputs.json_fields import record
from benchmarks.repair import SCENARIOS
from benchmarks.runner.image import ROOT
from benchmarks.walkthrough import Stopped, failure_cause
from benchmarks.walkthrough.desk import Desk, serve
from benchmarks.walkthrough.pipeline import Pipeline
from benchmarks.walkthrough.runtime import WORKER, Deployment, Journal


def _enable(owner: Journal) -> None:
    """Apply the advertised trial allowance once, unless the operator edited it."""
    budget = record(owner.api("operations")["budget"])
    if budget["revision"] == "1" and not budget["allow_credits"]:
        owner.api(
            "operations/budget",
            {
                **budget,
                "credit_limit": "5",
                "allow_credits": True,
                "unpriced_call_limit": 24,
            },
        )


def _refresh_models(owner: Journal, stop: Event) -> None:
    """Keep the local account picker current without starting model turns."""
    while not stop.is_set():
        try:
            dispatch(
                WORKER,
                "discover_models",
                {},
                database=owner.database,
                connections=account_environment(),
            )
        except ValueError, OSError, subprocess.TimeoutExpired:
            logging.warning("Codex model discovery did not complete")
        stop.wait(60)


def _walk(root: Path) -> None:
    """Own all temporary services until the local operator closes the walkthrough."""
    with ExitStack() as resources:
        deployment = Deployment(root, resources)
        owner = deployment.start()
        stop = Event()
        catalog = Thread(
            target=_refresh_models, args=(owner, stop), daemon=True
        )
        catalog.start()
        resources.callback(catalog.join, 16)
        resources.callback(stop.set)
        desk = Desk(root / "case", owner.url)
        url = resources.enter_context(serve(desk))
        print(
            f"\nAgent replay               {url}\n"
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
                print("Open the Agent replay link above.", flush=True)
        desk.ready.wait()
        try:
            _enable(owner)
            Pipeline(deployment, owner, desk.directory, desk.progress).run(
                SCENARIOS[desk.name], desk.update
            )
        except Exception as error:
            # Task groups can wrap a single MCP or billing failure. Only show
            # known explanations. Process errors may include sensitive paths.
            with (root / "failure.log").open("w") as output:
                traceback.print_exc(file=output)
            cause = failure_cause(error)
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


def _evidence_root() -> Path:
    """Use an owner-only directory, falling back when mounted permissions fail."""
    configured = os.environ.get("MEMSCOPE_WALKTHROUGH_RESULTS")
    directory = Path(configured) if configured else ROOT / "benchmarks/results"
    directory.mkdir(parents=True, exist_ok=True)
    root = Path(mkdtemp(prefix="walkthrough-", dir=directory))
    root.chmod(0o700)
    if stat.S_IMODE(root.stat().st_mode) == 0o700:
        return root
    root.rmdir()
    return Path(mkdtemp(prefix="walkthrough-"))


def main() -> None:
    """Protect evidence at rest and clean up interrupted runs."""
    os.umask(0o077)
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGHUP, _stop)
    root = _evidence_root()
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
