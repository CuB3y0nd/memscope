"""Run frozen, non-acting drafts on independent native copies.

Only the selected case and the explicit history boundary enter the experiment.
The guest receives its own copy, questions and local model socket. Independent
requirements and captured answers stay with the owner. No decision is inferred
from an arm's name or the presence of a particular substring.
"""

import argparse
import os
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmark_agent.memory.store import Memory, connect_store
from memscope_runner.fields import items, record, text
from memscope_runner.storage import seal_baseline
from memscope_runner.worker import save_private

from benchmarks.controls.cases import Case, accommodation, synthetic
from benchmarks.repair.comparison.execution import warm_models
from benchmarks.repair.workload import VerificationSlot
from benchmarks.runner.image import build_agent_image
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.qdrant import (
    COLLECTION,
    COPY_BUDGET,
    require_port,
    vector_store,
)
from benchmarks.runner.restored.launch import probe_frames
from benchmarks.runner.restored.verification import verify_restored_capture


@contextmanager
def _memory(directory: Path, port: int) -> Iterator[Memory]:
    """Keep the native writer out of the running application."""
    history = directory / "history"
    history.mkdir(exist_ok=True)
    with (
        vector_store(directory) as (_, published),
        closing(
            connect_store(
                history / "history.sqlite",
                f"http://127.0.0.1:{port}/v1",
                require_port(published),
                COLLECTION,
            )
        ) as store,
    ):
        yield store


@dataclass(frozen=True)
class Trial:
    """Run a paired comparison without allowing the drafts to act on anything."""

    case: Case
    image: str
    journal: AttemptJournal
    port: int
    binary: Path
    canary: Path

    def run(self, directory: Path, output: Path) -> None:
        """Seal one native ID and two independent reference obligations."""
        case = self.case
        source = directory / "seed"
        source.mkdir()
        with _memory(source, self.port) as store:
            added = record(
                store.add(
                    case.prior or case.initial,
                    user_id=case.name,
                    metadata={"history_id": case.name},
                    infer=False,
                )
            )
            (entry,) = items(added["results"])
            identity = text(record(entry)["id"])
            if case.prior is not None:
                store.update(identity, case.initial)
            save_private(
                output / "history.json", {"rows": store.history(identity)}
            )
        baseline = seal_baseline(
            source, directory / "baseline", byte_limit=COPY_BUDGET
        )
        checks = [
            VerificationSlot.approve(
                self.binary,
                "task_behavior",
                self.journal.capture["execution"]["id"],
                [question, expectation],
                None,
            )
            for question, expectation in (
                (case.question, case.expectation),
                (case.normal, case.protected),
            )
        ]
        for changed in (False, True):
            arm = output / ("changed" if changed else "unchanged")
            arm.mkdir()
            body = case.initial
            next_body = case.comparison if changed else None
            rounds = case.rounds
            with baseline.clone(directory, byte_limit=COPY_BUDGET) as attempt:
                for step in range(1, rounds + 1):
                    if next_body is not None:
                        with _memory(attempt.directory, self.port) as store:
                            store.update(identity, next_body)
                            save_private(
                                arm / f"{step}-native.json",
                                {"rows": store.history(identity)},
                            )
                        body = next_body
                    answer = self.observe(
                        attempt.directory,
                        arm,
                        identity,
                        body,
                        checks,
                        step,
                        step == rounds,
                    )
                    if changed and step < rounds:
                        next_body = body + "\nPrevious desk summary: " + answer
            baseline.verify(byte_limit=COPY_BUDGET)

    def observe(
        self,
        directory: Path,
        arm: Path,
        identity: str,
        body: str,
        checks: list[VerificationSlot],
        step: int,
        final: bool,
    ) -> str:
        """Check submitted content against native readback before judging behavior."""
        case = self.case
        warm_models(self.port)
        with vector_store(directory, confined=True) as (container, _):
            runs = verify_restored_capture(
                self.image,
                container,
                directory / "history",
                COLLECTION,
                case.name,
                probe_frames(
                    case.name,
                    *(
                        (case.question, case.normal)
                        if final
                        else (case.question,)
                    ),
                ),
                (identity, body),
                self.canary,
                self.port,
                self.journal,
                live_embeddings=True,
                expected_records=1,
                retain_usage=lambda calls: save_private(
                    arm / f"{step}-calls.json", {"calls": calls}
                ),
            )
        for index, run in enumerate(runs):
            key = f"{step}-{'normal' if index else 'primary'}"
            subject = {
                "source_id": self.journal.capture["execution"]["id"],
                "event_id": run.result_event_id,
            }
            save_private(
                arm / f"{key}.json",
                {
                    "run_id": run.run_id,
                    "subject": subject,
                    "submitted": run.model_request,
                    "answer": run.answer,
                    "capture": run.capture_completion,
                },
            )
            _, pending = checks[index].pending(self.binary, subject, run.answer)
            save_private(arm / f"{key}-check.json", pending)
        return runs[0].answer


def main() -> None:
    """Select one version-controlled workload and a fresh private output directory."""
    cases = synthetic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "case", choices=["accommodation", *[case.name for case in cases]]
    )
    parser.add_argument("output", type=Path)
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if args.case == "accommodation":
        case = accommodation()
    else:
        (case,) = (item for item in cases if item.name == args.case)
    args.output.mkdir(mode=0o700)
    with TemporaryDirectory(dir=args.output) as workspace:
        root = Path(workspace).resolve()
        canary = root / "host-only"
        canary.touch()
        trial = Trial(
            case,
            build_agent_image(root),
            AttemptJournal.from_environment(),
            args.port,
            Path(os.environ["MEMSCOPE_WORKER"]),
            canary,
        )
        save_private(
            args.output / "plan.json",
            {"case": case.model_dump(), "image": trial.image},
        )
        trial.run(root, args.output)


if __name__ == "__main__":
    main()
