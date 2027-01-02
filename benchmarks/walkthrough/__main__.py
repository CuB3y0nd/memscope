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

from benchmark_agent.model.client import MODEL_TIMEOUT
from benchmark_agent.protocol import AnswerLimitExceeded
from memscope_runner.fields import record, text
from memscope_runner.worker import WORKER, dispatch, read, save_private
from memscope_runner.workflow import Row, Stopped, failure_cause
from memscope_runner.workflow.coordinator import monitor, monitor_usage
from memscope_runner.workflow.providers.codex.account import account_environment

from benchmarks.repair.execution import Verification
from benchmarks.repair.workload import approve_preset
from benchmarks.runner.deployment import Deployment, Journal, process
from benchmarks.runner.image import ROOT
from benchmarks.scenarios import catalog
from benchmarks.walkthrough.desk import Desk, serve
from benchmarks.walkthrough.experiments import (
    advance_usage_experiments,
    complete_usage_experiment,
    register_usage_experiments,
)
from benchmarks.walkthrough.retry import (
    RecallRetry,
    available_retries,
    available_usage_retries,
)
from benchmarks.walkthrough.traffic import (
    MEMORY_USAGE_SCENARIOS,
    replay_timeout,
    usage_statement,
)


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
                "analyst": {
                    "model": "kimi-code/kimi-for-coding",
                    "reasoning": "high",
                },
                "reviewer": {
                    "model": "kimi-code/kimi-for-coding",
                    "reasoning": "low",
                },
            },
        )


def _discover_models(owner: Journal) -> None:
    """Read the signed-in catalog once before enabling any paid work."""
    dispatch(
        WORKER,
        "discover_models",
        {},
        database=owner.database,
        connections=account_environment(),
        timeout=90,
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
            "protect"
            if desk.protect_replies and desk.name not in MEMORY_USAGE_SCENARIOS
            else "observe",
        ],
        owner.environment(),
    ) as application:
        workload = desk.directory / "input.json"
        preparation_deadline = monotonic() + MODEL_TIMEOUT + 90
        while not workload.exists() and application.poll() is None:
            if monotonic() >= preparation_deadline:
                raise Stopped(
                    "Application input preparation exceeded its 600-second model boundary."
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
) -> tuple[dict[str, RecallRetry], dict[str, str]]:
    """Enroll an actual trigger and run its normal worker alongside the application."""
    root = desk.directory
    root.mkdir(mode=0o700)
    owner.connect()
    _enable(owner)
    memory_usage = desk.name in catalog("memory-utilization") and (
        not desk.protect_replies or desk.name in MEMORY_USAGE_SCENARIOS
    )
    with owner.owner():
        approval = approve_preset(
            WORKER,
            "memory_usage" if memory_usage else "source_fidelity",
            owner.attempt.capture["execution" if memory_usage else "backend"][
                "id"
            ],
            name="Memory Usage" if memory_usage else "Memory Integrity",
            continuous=True,
            investigate=not manual_investigation and not memory_usage,
            statement=usage_statement(desk.name) if memory_usage else None,
        )
        dispatch(WORKER, "enroll", approval)
    save_private(root / "approval.json", approval)
    finished = Event()
    cancel = Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        if memory_usage:
            background = pool.submit(
                monitor_usage, owner, root, approval, finished, cancel
            )
        else:
            background = pool.submit(
                monitor,
                owner,
                root,
                approval,
                finished,
                cancel,
                wait_for_preparation=manual_investigation,
            )
        try:
            _replay(owner, desk)
            finished.set()
            candidates = background.result()
        finally:
            cancel.set()
            finished.set()
    usage_retries: dict[str, RecallRetry] = {}
    experiments: dict[str, str] = {}
    if memory_usage:
        usage_retries = available_usage_retries(owner, root)
        experiments = register_usage_experiments(owner, usage_retries)
        desk.register_retries(usage_retries)

    def publish(finding: Row, repair: Path) -> None:
        if desk.protect_replies:
            reference = (text(finding["id"]), text(finding["revision"]))
            desk.register_retries(available_retries(root, {reference: repair}))

    Verification(deployment, owner, root).run(
        candidates,
        on_verified=publish,
        between_decisions=lambda: _retry(desk, deployment, wait=False),
    )
    desk.finish_review()
    return usage_retries, experiments


def _retry(
    desk: Desk,
    deployment: Deployment,
    *,
    wait: bool,
    owner: Journal | None = None,
    experiments: dict[str, str] | None = None,
) -> None:
    """Run a queued retry without changing any other Finding's approval."""
    try:
        request, retry = desk.retries.get(block=wait)
    except Empty:
        return
    experiment = (experiments or {}).get(request)
    try:
        answer = retry.run(deployment)
    except Exception:
        logging.exception("The verified-copy retry did not complete")
        if owner is not None and experiment is not None:
            complete_usage_experiment(
                owner, experiment, False, "The isolated retry did not complete."
            )
        desk.finish_retry(request, None)
    else:
        if owner is not None and experiment is not None:
            repaired = answer[0] if isinstance(answer, tuple) else answer
            complete_usage_experiment(owner, experiment, True, repaired)
        desk.finish_retry(request, answer)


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
        usage_retries: dict[str, RecallRetry] = {}
        experiments: dict[str, str] = {}
        try:
            usage_retries, experiments = _launch(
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
            desk.finish_review()
            print(message, flush=True)
        while True:
            advance_usage_experiments(
                owner,
                desk,
                usage_retries,
                experiments,
                automatic=desk.name in MEMORY_USAGE_SCENARIOS
                and not desk.protect_replies,
            )
            _retry(
                desk,
                deployment,
                wait=False,
                owner=owner,
                experiments=experiments,
            )
            sleep(1)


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


if __name__ == "__main__":
    main()
