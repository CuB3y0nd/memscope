"""Run the timed development study or recheck an existing local capture."""

import argparse
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import sleep

from benchmarks.application import ingestion_requests
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.prepared import read_prepared
from runner.discovery.audit import audit, reviewed_write
from runner.discovery.evidence import verify
from runner.discovery.monitor import inspect
from runner.probes.plan import digest
from runner.probes.release import export_observation

_REVIEWERS = 2


def observe(
    workload: Path, plan: Path, root: Path, screen: str, reviewer: str
) -> None:
    """Follow committed batches while an independent process dispatches tasks.

    The child runs the ordinary agent entry. A slow or failed review cannot
    postpone the agent's next task. Only this explicit command can send the
    approved history and stored claims for online screening and confirmation.
    """
    history, task = read_prepared(workload)
    if task is not None:
        raise ValueError("Expected an ingestion-only history")
    root.mkdir(mode=0o700)
    target = root / "origin"
    approved = root / "inputs"
    approved.mkdir(mode=0o700)
    prepared = approved / "input.json"
    prepared.write_bytes(workload.read_bytes())
    if digest(prepared) != digest(workload):
        raise ValueError("History changed during setup")
    save_private(
        root / "profile.json",
        {
            "workload": digest(workload),
            "plan": digest(plan),
            "screen": screen,
            "reviewer": reviewer,
        },
    )
    with (
        ThreadPoolExecutor(max_workers=_REVIEWERS) as pool,
        subprocess.Popen(
            [
                "./scripts/check",
                "journal",
                "--timed-history",
                str(prepared.resolve()),
                str(plan.resolve()),
                str(target.resolve()),
            ]
        ) as process,
    ):
        reviews = []
        for number, frame in enumerate(ingestion_requests(history)):
            batch = target / f"batch-{number}.json"
            while not batch.exists() and process.poll() is None:
                sleep(0.1)
            if not batch.exists():
                raise ValueError("Stopped without a complete batch")
            reviews.extend(
                inspect(
                    batch,
                    frame,
                    root / f"batch-{number}",
                    screen,
                    reviewer,
                    pool,
                )
            )
            print(f"Recorded screen for batch {number + 1}.", flush=True)
        if process.wait():
            raise ValueError("Timed workload failed")
        for review in reviews:
            review.result()


def main() -> None:
    """Keep development egress opt-in and separate from the Target."""
    parser = argparse.ArgumentParser(
        prog="./scripts/check runner discovery", description=__doc__
    )
    commands = parser.add_subparsers(dest="action", required=True)
    live = commands.add_parser(
        "observe", help="Send approved batches for subscription model review"
    )
    live.add_argument("--screen", required=True)
    review = commands.add_parser(
        "audit",
        help="Review all remaining writes and answers or verify a report offline",
    )
    review.add_argument("--offline", action="store_true")
    export = commands.add_parser(
        "export", help="Verify one source review offline for owner inspection"
    )
    export.add_argument(
        "--batch", required=True, type=int, help="Zero-based extraction"
    )
    export.add_argument(
        "--write",
        required=True,
        type=int,
        help="Zero-based write within that extraction",
    )
    export.add_argument("--title", required=True)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument(
        "--with-comparison",
        action="store_true",
        help="Verify the native comparison attached to this reviewed write",
    )
    for command in (live, review, export):
        command.add_argument("--reviewer", required=True)
        command.add_argument("workload", type=Path)
        command.add_argument("plan", type=Path)
        command.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "export":
        _, groups, _ = verify(args.directory, args.workload, args.plan)
        claim, receipt = reviewed_write(
            args.directory, groups, args.batch, args.write, args.reviewer
        )
        export_observation(
            claim,
            receipt,
            args.reviewer,
            args.title,
            args.output,
            comparison=args.directory if args.with_comparison else None,
        )
        return
    if args.action == "audit":
        audit(
            args.workload,
            args.plan,
            args.directory,
            reviewer=args.reviewer,
            offline=args.offline,
        )
        return
    observe(
        args.workload, args.plan, args.directory, args.screen, args.reviewer
    )


if __name__ == "__main__":
    main()
