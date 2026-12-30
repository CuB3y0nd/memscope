"""Run the benchmark agent's bounded JSON Lines application entry."""

import argparse
import asyncio
import json
import logging
import os
import sys
from contextlib import ExitStack, closing, redirect_stdout
from dataclasses import asdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from agents import set_tracing_disabled
from benchmark_agent.memory.context import RecordedRecall
from benchmark_agent.model.bash import Bash, RecordedBash
from benchmark_agent.model.client import answer_client
from benchmark_agent.profile import model_url
from benchmark_agent.protocol import serve
from memscope import MemScope
from memscope.capture.completion import ProducerCompletion
from qdrant_client import QdrantClient


def main() -> int:
    """Serve approved input from stdin and return the actual application exit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trace-output", type=Path, help="Save the final task's private trace."
    )
    parser.add_argument(
        "--capture-completion-output",
        type=Path,
        help="Save the finite SDK completion report for the owning launcher.",
    )
    parser.add_argument(
        "--native-dates",
        action="store_true",
        help="Use unmodified Mem0 date behavior for a separate control.",
    )
    parser.add_argument("--recorded-native-day", type=date.fromisoformat)
    parser.add_argument("--recorded-recall", type=Path, help=argparse.SUPPRESS)
    parser.add_argument(
        "--history-db",
        type=Path,
        help="SQLite file in the approved native runtime.",
    )
    parser.add_argument(
        "--session-db",
        type=Path,
        help="SQLite session state owned by the workload launcher.",
    )
    parser.add_argument(
        "--collection",
        help="Existing native collection in the approved runtime.",
    )
    parser.add_argument(
        "--native-credential",
        type=Path,
        help="Owner-issued credential scoped to an existing native collection.",
    )
    parser.add_argument(
        "--model-socket",
        type=Path,
        help="Trusted Unix socket for answer requests.",
    )
    sandbox = parser.add_mutually_exclusive_group()
    sandbox.add_argument(
        "--sandbox-socket",
        type=Path,
        help="Approved private Unix socket for Bash.",
    )
    sandbox.add_argument(
        "--recorded-bash",
        type=Path,
        help="Owner-verified tool outputs for one historical task.",
    )
    parser.add_argument(
        "--ready-fd",
        type=int,
        help="Notify an owning launcher when task input can begin.",
    )
    args = parser.parse_args()
    if (args.history_db is None) != (args.collection is None):
        parser.error("--history-db and --collection require each other")
    if args.native_credential is not None and args.history_db is None:
        parser.error(
            "--native-credential requires an existing native collection"
        )
    if args.recorded_recall is not None and (
        args.history_db is None
        or args.native_credential is not None
        or os.environ.get("MEMSCOPE_PROTECTION_SOCKET")
    ):
        parser.error("Recorded recall requires an isolated replay")
    for path in (args.trace_output, args.capture_completion_output):
        if path is not None and path.exists():
            parser.error("Each output must name a new file")
    if (
        args.trace_output is not None
        and args.trace_output == args.capture_completion_output
    ):
        parser.error("The trace and capture completion need distinct paths")
    try:
        bash = (
            RecordedBash(args.recorded_bash)
            if args.recorded_bash
            else Bash(args.sandbox_socket)
            if args.sandbox_socket
            else None
        )
        endpoint = model_url()
        recall = (
            RecordedRecall.read(args.recorded_recall)
            if args.recorded_recall
            else None
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    # This process connects only to approved local services. Native Mem0
    # creates its OpenAI client internally and reads proxy settings at startup.
    for key in ("http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(key, None)
        os.environ.pop(key.upper(), None)
    set_tracing_disabled(True)
    os.environ["MEM0_TELEMETRY"] = "false"

    from benchmark_agent.application import BenchmarkAgent
    from benchmark_agent.memory.store import connect_store, open_store

    qdrant_port = int(os.environ.get("QDRANT_PORT", "6333"))
    output = sys.stdout
    sdk = MemScope()
    target = None
    try:
        with redirect_stdout(sys.stderr), ExitStack() as resources:
            directory = Path(
                resources.enter_context(
                    TemporaryDirectory(prefix="memscope-benchmark-agent-")
                )
            )
            runtime = resources.enter_context(asyncio.Runner())
            if args.history_db is None:
                store, _ = resources.enter_context(
                    open_store(
                        directory / "history.sqlite", endpoint, qdrant_port
                    )
                )
            else:
                qdrant = (
                    resources.enter_context(
                        closing(
                            QdrantClient(
                                host="127.0.0.1",
                                port=qdrant_port,
                                https=False,
                                api_key=args.native_credential.read_text(
                                    encoding="utf-8"
                                ).strip(),
                                trust_env=False,
                                check_compatibility=False,
                            )
                        )
                    )
                    if args.native_credential is not None
                    else None
                )
                store = resources.enter_context(
                    closing(
                        connect_store(
                            args.history_db,
                            endpoint,
                            qdrant_port,
                            args.collection,
                            qdrant=qdrant,
                        )
                    )
                )
            model = answer_client(endpoint, socket=args.model_socket)
            resources.callback(lambda: runtime.run(model.close()))
            sdk.wait_until_ready(2.0)
            target = BenchmarkAgent(
                store,
                model,
                sdk,
                args.session_db or directory / "sessions.sqlite",
                historical_dates=not args.native_dates,
                bash=bash,
                recorded_native_day=args.recorded_native_day,
                recorded_recall=recall,
            )
            if args.ready_fd is not None:
                with os.fdopen(args.ready_fd, "wb") as readiness:
                    readiness.write(b"1")
            result = serve(
                sys.stdin.buffer,
                output,
                lambda request: runtime.run(
                    sdk.task.outcome(target.handle(request))
                ),
            )
            if isinstance(bash, RecordedBash):
                bash.finish()
            return result
    finally:
        with redirect_stdout(sys.stderr):
            completion = sdk.finish()
        reports = _completion_claims(completion)
        if args.capture_completion_output is not None:
            _save_completion(args.capture_completion_output, reports)
        if (
            args.trace_output is not None
            and target is not None
            and target.trace is not None
        ):
            trace = target.trace
            trace["journal_delivery_confirmed"] = len(completion) >= 2 and all(
                report is not None and report.delivery == "drained"
                for report in completion.values()
            )
            trace["capture_completion"] = reports
            _save_private_json(args.trace_output, trace)


def _completion_claims(
    completion: dict[str, ProducerCompletion | None],
) -> dict[str, object]:
    """Encode collector counts as exact decimals in retained evidence."""
    claims: dict[str, object] = {}
    for source, report in completion.items():
        claim = asdict(report) if report is not None else None
        if claim is not None and report is not None:
            claim.update(
                known_lost=str(report.known_lost),
                unconfirmed=str(report.unconfirmed),
                unsettled=str(report.unsettled),
            )
        claims[source] = claim
    return claims


def _save_completion(path: Path, reports: dict[str, object]) -> None:
    """Record capture failure separately from the application's actual exit."""
    try:
        _save_private_json(path, reports)
    except OSError:
        logging.warning(
            "Could not retain the final capture report", exc_info=True
        )


def _save_private_json(path: Path, content: dict[str, object]) -> None:
    """Save evidence for the owner without altering an existing file."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        json.dump(content, output, ensure_ascii=False, indent=2)
        output.write("\n")


if __name__ == "__main__":
    raise SystemExit(main())
