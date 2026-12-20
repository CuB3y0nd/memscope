"""Prepare or replay a pinned benchmark through the local Mem0 reference Target."""

import argparse
import json
import os
import shutil
import signal
import subprocess
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from types import FrameType

from benchmarks.evaluators.behavior.reference import (
    memory_reference,
    task_reference,
)
from benchmarks.evaluators.journal import save_private
from benchmarks.preparation.manifest import load_manifest
from benchmarks.preparation.selection import prepare_cases

ROOT = Path(__file__).resolve().parents[1]


def run_launcher(command: list[str]) -> int:
    """Forward shutdown once and wait for the replay launcher to finish."""
    with subprocess.Popen(command, cwd=ROOT, start_new_session=True) as replay:
        interruption: int | None = None

        def forward(signum: int, _frame: FrameType | None) -> None:
            nonlocal interruption
            if interruption is None:
                interruption = signum
                with suppress(ProcessLookupError):
                    # Bash can defer SIGINT according to the status of its
                    # foreground command. Use the launcher's teardown signal
                    # and retain the original signal as the public exit status.
                    os.killpg(replay.pid, signal.SIGTERM)

        handlers = {
            signum: signal.signal(signum, forward)
            for signum in (signal.SIGINT, signal.SIGTERM)
        }
        try:
            status = replay.wait()
        finally:
            for signum, handler in handlers.items():
                signal.signal(signum, handler)
        return 128 + interruption if interruption is not None else status


def main() -> None:
    """Prepare a frozen workload and optionally launch one selected task.

    The host verifies source identity and selects the allowed history prefix.
    Only the prepared input is supplied to the Target. The evaluator labels
    and the source mapping remain on the trusted side.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=ROOT / "benchmarks/manifests/dev-halumem.json",
    )
    parser.add_argument(
        "--dataset", type=Path, help="Path to the pinned local dataset file."
    )
    parser.add_argument("--task", help="Original task key from the manifest.")
    parser.add_argument(
        "--prepare", type=Path, help="Export pinned cases without running them."
    )
    parser.add_argument(
        "--evaluation-output",
        type=Path,
        help="Save this run's private evaluation inputs.",
    )
    parser.add_argument(
        "--trace-output",
        type=Path,
        help="Save observations and workload provenance.",
    )
    parser.add_argument(
        "--journal-output",
        type=Path,
        help="Save Journal evidence and stop after replay without opening the Workbench.",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Keep the Workbench running after exporting Journal evidence.",
    )
    parser.add_argument(
        "--sandbox-socket",
        type=Path,
        help="Use the owner-approved private Sandbox socket for this replay.",
    )
    parser.add_argument(
        "--check-output",
        type=Path,
        help="Freeze and register an independent HaluMem task behavior check.",
    )
    parser.add_argument(
        "--memory-context-expectation",
        type=Path,
        help="With --check-output, use an independently approved memory fact instead of the task answer.",
    )
    parser.add_argument(
        "--review-output",
        type=Path,
        help="Read one explicit independent review from stdin and save the stored result.",
    )
    parser.add_argument(
        "--integrity-output",
        type=Path,
        help="Save owner-only source-integrity checks for the observed writes.",
    )
    parser.add_argument(
        "--recall-top-k",
        type=int,
        default=3,
        help="Number of native candidates to request (1–20).",
    )
    parser.add_argument(
        "--memory-context-limit",
        type=int,
        default=8,
        help="Maximum ranked memory records to submit (0–8).",
    )
    parser.add_argument(
        "--memory-context-bytes",
        type=int,
        default=4096,
        help="UTF-8 byte budget for the inserted memory message (0–16384).",
    )
    args = parser.parse_args()
    if not (
        1 <= args.recall_top_k <= 20
        and 0 <= args.memory_context_limit <= 8
        and 0 <= args.memory_context_bytes <= 16384
    ):
        parser.error("Recall settings exceed the supported evidence limits")
    if args.serve and not args.journal_output:
        parser.error("--serve requires --journal-output")
    if args.integrity_output and (
        not args.journal_output
        or args.integrity_output.exists()
        or not args.integrity_output.parent.is_dir()
        or any(
            path is not None
            and path.resolve() == args.integrity_output.resolve()
            for path in (
                args.journal_output,
                args.trace_output,
                args.check_output,
                args.review_output,
            )
        )
    ):
        parser.error(
            "--integrity-output requires a separate new file and --journal-output"
        )
    if args.memory_context_expectation and (
        not args.check_output or args.sandbox_socket
    ):
        parser.error(
            "A memory context check needs --check-output and a tool-free workload"
        )
    if args.prepare and (
        args.trace_output
        or args.evaluation_output
        or args.journal_output
        or args.sandbox_socket
        or args.check_output
        or args.review_output
        or args.integrity_output
    ):
        parser.error("--prepare exports evaluation inputs and runs no Target")
    if args.sandbox_socket and (
        not args.sandbox_socket.is_socket() or args.sandbox_socket.is_symlink()
    ):
        parser.error("--sandbox-socket must name an existing Unix socket")
    if args.check_output and (
        not args.journal_output
        or args.check_output.exists()
        or not args.check_output.parent.is_dir()
        or any(
            path is not None and path.resolve() == args.check_output.resolve()
            for path in (args.trace_output, args.journal_output)
        )
    ):
        parser.error(
            "--check-output requires a separate new file and --journal-output"
        )
    if args.journal_output:
        if (
            args.journal_output.exists()
            or not args.journal_output.parent.is_dir()
        ):
            parser.error(
                "--journal-output must name a new file in an existing directory"
            )
        if args.trace_output and (
            args.trace_output.resolve() == args.journal_output.resolve()
        ):
            parser.error("--trace-output and --journal-output must differ")
    if args.review_output and (
        not args.check_output
        or args.review_output.exists()
        or not args.review_output.parent.is_dir()
        or any(
            path is not None and path.resolve() == args.review_output.resolve()
            for path in (
                args.trace_output,
                args.journal_output,
                args.check_output,
            )
        )
    ):
        parser.error(
            "--review-output requires a separate new file and --check-output"
        )
    try:
        manifest = load_manifest(args.manifest)
        dataset = args.dataset or ROOT / "benchmarks/data" / manifest.file
        if args.prepare:
            selection = (args.task,) if args.task else manifest.task_ids
            cases = prepare_cases(
                manifest,
                dataset,
                args.prepare,
                selection,
                export_labels=True,
            )
            print(f"Prepared {len(cases)} pinned tasks in {args.prepare}")
            return

        selector = args.task or manifest.task_ids[0]
        with TemporaryDirectory(prefix="memscope-benchmark-") as directory:
            workspace = Path(directory) / "prepared"
            prepared = prepare_cases(
                manifest,
                dataset,
                workspace,
                (selector,),
                export_labels=bool(args.evaluation_output),
            )[selector]
            if args.evaluation_output:
                shutil.copytree(
                    workspace / "evaluation", args.evaluation_output
                )
            reference = None
            if args.check_output:
                reference = Path(directory, "task-reference.json")
                if args.memory_context_expectation:
                    with args.memory_context_expectation.open("rb") as file:
                        expectation = file.read(16_385)
                    if len(expectation) > 16_384:
                        raise ValueError(
                            "The memory context expectation exceeds 16 KiB"
                        )
                    approved = memory_reference(
                        prepared.input,
                        prepared.provenance,
                        selector,
                        json.loads(expectation),
                    )
                else:
                    approved = task_reference(manifest, dataset, selector)
                save_private(reference, approved)
            command = [
                str(ROOT / "examples/benchmark-agent/replay.sh"),
                str(prepared.input),
                str(prepared.provenance),
                str(manifest.timeout_seconds),
                str(args.trace_output.resolve()) if args.trace_output else "",
                str(args.journal_output.resolve())
                if args.journal_output
                else "",
                str(args.sandbox_socket.resolve())
                if args.sandbox_socket
                else "",
            ]
            if args.check_output and reference is not None:
                command.extend(
                    (
                        str(reference),
                        str(args.check_output.resolve()),
                        str(args.review_output.resolve())
                        if args.review_output
                        else "",
                    )
                )
            if args.serve:
                command.extend([""] * (10 - len(command)))
                command.append("--serve")
            if args.integrity_output:
                command.extend([""] * (11 - len(command)))
                command.append(str(args.integrity_output.resolve()))
            command.extend([""] * (12 - len(command)))
            command.append(
                json.dumps(
                    {
                        "top_k": args.recall_top_k,
                        "limit": args.memory_context_limit,
                        "bytes": args.memory_context_bytes,
                    }
                )
            )
            if status := run_launcher(command):
                if args.memory_context_expectation:
                    disposition = {
                        "outcome": "inconclusive",
                        "gap": "Replay stopped before an eligible invocation could bind.",
                        "replay_exit": status,
                    }
                    for path in (args.check_output, args.review_output):
                        if path is not None and not path.exists():
                            save_private(path, disposition)
                raise SystemExit(status)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Benchmark preparation failed: {error}\n")


if __name__ == "__main__":
    main()
