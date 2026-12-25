"""Run one paused question against a verified repair in a disposable clone."""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from memscope_runner.fields import items, record, text
from memscope_runner.repair import stopped_target
from memscope_runner.worker import read, save_private

from benchmarks.repair.comparison.execution import AppliedTarget, execute
from benchmarks.runner.deployment import Deployment
from benchmarks.runner.restored.verification import qualified_task


@dataclass(frozen=True)
class Retry:
    """An immutable original read-only question and its verified repair."""

    frame: dict[str, object]
    repair: Path

    def run(self, deployment: Deployment) -> str:
        """Verify the repair state again and observe a fresh model invocation."""
        target = self.repair / "target"
        request_id = uuid4().hex
        frame = {**self.frame, "request_id": request_id}
        qualified_task(frame)
        plan = read(self.repair / "plan.json")
        receipt = read(target / "receipt.json")
        stopped = read(target / "stopped.json")
        if (
            read(target / "recheck.json")["state"] != "verified"
            or receipt["commit"] != "committed"
        ):
            raise ValueError("Replay needs a verified native repair")
        restored = AppliedTarget(
            target / "state",
            target / "committed-manifest.json",
            text(receipt["after_points_sha256"]),
        )
        with TemporaryDirectory(prefix="replay-retry-") as directory:
            scratch = Path(directory)
            owner = deployment.journal(f"retry_{request_id[:16]}")
            canary = scratch / "run"
            canary.mkdir()
            with (
                stopped_target(target) as instance,
                restored.clone(scratch) as copy,
                owner.owner(),
            ):
                if instance != stopped["instance"]:
                    raise ValueError("The target lifecycle changed")
                runs, _, _ = execute(
                    plan,
                    "treatment",
                    text(stopped["image_sha256"]),
                    canary,
                    owner.attempt,
                    8080,
                    owner.directory / "retry.json",
                    {
                        "records": plan["records"],
                        "comparison": {
                            "task_entry_points_sha256": restored.points_sha256
                        },
                    },
                    (frame,),
                    None,
                    copy,
                )
            (run,) = runs
            save_private(
                owner.directory / "retry-origin.json",
                {"original": self.frame["request_id"], "retry": run.request_id},
            )
        return run.answer


def available_retries(
    directory: Path, verified: dict[tuple[str, str], Path]
) -> dict[str, Retry]:
    """Bind only held questions that a single verified repair can address."""
    entries = {}
    for path in (directory / "origin/tasks").glob("*/held.json"):
        held = read(path)
        frame = record(held["frame"])
        findings = items(held["findings"])
        if frame["remember_input"] or len(findings) != 1:
            continue
        ref = record(findings[0])
        repair = verified.get((text(ref["id"]), text(ref["revision"])))
        if repair is not None and held["status"] == "memory_review_pending":
            entries[text(frame["request_id"])] = Retry(frame, repair)
    return entries
