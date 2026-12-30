"""Start one browser-driven walkthrough. No operator input is read on stdin."""

import logging
import os
import signal
import stat
import subprocess
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from queue import Empty
from tempfile import mkdtemp
from threading import Event
from time import monotonic, sleep
from urllib.parse import quote

from benchmark_agent.profile import ANSWER_TIMEOUT_SECONDS
from benchmark_agent.protocol import AnswerLimitExceeded
from memscope_runner.fields import items, record, text
from memscope_runner.worker import WORKER, dispatch, read, save_private
from memscope_runner.workflow import Row, Stopped, failure_cause
from memscope_runner.workflow.coordinator import monitor
from memscope_runner.workflow.providers.codex.account import account_environment
from memscope_runner.workflow.providers.kimi import runtime as kimi

from benchmarks.repair.execution import Verification
from benchmarks.runner.deployment import Deployment, Journal, process
from benchmarks.runner.image import ROOT
from benchmarks.walkthrough import triggers
from benchmarks.walkthrough.desk import Desk, serve
from benchmarks.walkthrough.retry import VersionFinding
from benchmarks.walkthrough.traffic import replay_timeout


def _enable(owner: Journal) -> None:
    """Apply the advertised trial allowance once, unless the operator edited it."""
    budget = record(owner.api("operations")["budget"])
    if budget["revision"] != "1" or budget["allow_credits"]:
        return
    codex_configured = bool(os.environ.get("MEMSCOPE_ANALYST_IMAGE"))
    kimi_configured = bool(os.environ.get("MEMSCOPE_KIMI_IMAGE"))
    if not codex_configured and not kimi_configured:
        raise Stopped("The walkthrough has no signed-in model provider.")
    budget.update(
        credit_limit="5" if codex_configured else "0",
        allow_credits=codex_configured,
        unpriced_call_limit=24 if kimi_configured else 0,
    )
    if not codex_configured:
        budget.update(
            analyst={
                "model": "kimi-code/kimi-for-coding",
                "reasoning": "high",
            },
            reviewer={
                "model": "kimi-code/kimi-for-coding",
                "reasoning": "low",
            },
        )
    owner.api("operations/budget", budget)


def _discover_models(owner: Journal) -> None:
    """Read the signed-in catalog once before enabling any paid work."""
    catalog = dispatch(
        WORKER,
        "discover_models",
        {},
        database=owner.database,
        connections={**account_environment(), **kimi.account_environment()},
        timeout=90,
    )
    if catalog["count"] == 0:
        raise Stopped(
            "No models were found. Check your provider login and restart the walkthrough."
        )


def _replay(owner: Journal, desk: Desk) -> None:
    """Publish only the application transcript and end of input."""
    with process(
        owner.directory,
        "capture",
        [
            sys.executable,
            "-m",
            "benchmarks.walkthrough.traffic",
            str(desk.directory),
            desk.name,
            "protect" if desk.protect_replies else "observe",
        ],
        owner.environment(),
    ) as application:
        workload = desk.directory / "input.json"
        preparation_deadline = monotonic() + ANSWER_TIMEOUT_SECONDS + 90
        while not workload.exists() and application.poll() is None:
            if monotonic() >= preparation_deadline:
                raise Stopped(
                    f"Application input preparation exceeded its {ANSWER_TIMEOUT_SECONDS + 90}-second boundary."
                )
            sleep(0.2)
        timeout = replay_timeout(workload) if workload.exists() else 1
        if application.wait(timeout=timeout):
            failure = desk.directory / "origin/failure.json"
            if (
                failure.is_file()
                and read(failure).get("error_type")
                == AnswerLimitExceeded.__name__
            ):
                desk.finish("answer_limit")
                raise Stopped(
                    "The local application reached its reply limit. No incomplete answer was accepted."
                )
            raise Stopped(
                "Application input failed. See the private capture log."
            )
    desk.finish()


def _launch(
    deployment: Deployment,
    owner: Journal,
    desk: Desk,
    *,
    manual_investigation: bool,
) -> None:
    """Enroll an actual trigger and run its normal worker alongside the application."""
    root = desk.directory
    root.mkdir(mode=0o700)
    owner.connect()
    _enable(owner)
    approvals = triggers.enroll(owner, investigate=not manual_investigation)
    save_private(root / "triggers.json", triggers.capture(owner))
    finished = Event()
    cancel = Event()

    def publish_finding(finding: Row) -> None:
        subject = record(finding["subject"])
        source, event = (
            quote(text(subject[field]), safe="")
            for field in ("source_id", "event_id")
        )
        if exact := VersionFinding.for_write(
            finding, owner.api(f"events/{source}/{event}")
        ):
            desk.publish_finding(exact)

    with ThreadPoolExecutor(max_workers=1) as pool:
        background = pool.submit(
            monitor,
            owner,
            root,
            approvals,
            finished,
            cancel,
            wait_for_preparation=manual_investigation,
            on_publication=publish_finding if desk.protect_replies else None,
        )
        try:
            _replay(owner, desk)
            finished.set()
            candidates = background.result()
        finally:
            cancel.set()
            finished.set()

    def publish(finding: Row, repair: Path) -> None:
        if desk.protect_replies:
            reference = (text(finding["id"]), text(finding["revision"]))
            desk.publish_verified_repair(reference, repair)

    Verification(deployment, owner, root, release_affected_inputs=True).run(
        candidates,
        on_verified=publish,
        between_decisions=lambda: _retry(desk, deployment, wait=False),
    )
    findings = owner.api("findings")
    save_private(root / "findings.json", findings)
    details = {}
    transitions = {}
    for finding in map(record, items(findings["findings"])):
        identity, revision = text(finding["id"]), text(finding["revision"])
        detail = owner.api(f"findings/{identity}/{revision}")
        details[identity] = detail["repair_attempts"]
        if transition := detail.get("transition"):
            transitions[f"{identity}/{revision}"] = transition
    save_private(root / "finding-attempts.json", details)
    save_private(root / "finding-transitions.json", transitions)
    desk.finish_review()


def _retry(desk: Desk, deployment: Deployment, *, wait: bool) -> None:
    """Run a queued retry without changing any other Finding's approval."""
    try:
        request, retry = desk.retries.get(block=wait)
    except Empty:
        return
    try:
        desk.finish_retry(request, retry.run(deployment))
    except Exception:
        logging.exception("The verified-copy retry did not complete")
        desk.finish_retry(request, None)


def _walk(root: Path) -> None:
    """Own all temporary services until the local operator closes the walkthrough."""
    manual_investigation = (
        os.environ.get("MEMSCOPE_REPLAY_MANUAL_INVESTIGATION") == "1"
    )
    with ExitStack() as resources:
        deployment = Deployment(root, resources)
        owner = deployment.start()
        _discover_models(owner)
        desk = Desk(root / "case", owner.url)
        url = resources.enter_context(serve(desk))
        print(
            f"\nAgent replay               {url}\n"
            f"Workbench                 {owner.url}/workbench\n"
            f"Workbench access token    {owner.read_token}\n\n"
            "Open the Agent replay link to choose a simulation.\n"
            "Press Ctrl+C to stop the walkthrough and release temporary services.\n",
            flush=True,
        )
        desk.ready.wait()
        try:
            _launch(
                deployment,
                owner,
                desk,
                manual_investigation=manual_investigation,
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
            desk.finish("interrupted")
            desk.finish_review(interrupted=True)
            print(message, flush=True)
        while True:
            _retry(desk, deployment, wait=True)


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
        print("\nWalkthrough stopped.", flush=True)
    except Stopped as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
