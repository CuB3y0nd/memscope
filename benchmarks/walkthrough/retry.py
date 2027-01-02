"""Run one paused question against a verified repair in a disposable clone."""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from memscope_runner.fields import items, record, text
from memscope_runner.repair import stopped_target
from memscope_runner.worker import read, save_private
from memscope_runner.workflow import Owner

from benchmarks.repair.comparison.execution import AppliedTarget, execute
from benchmarks.runner.deployment import MODEL_PORT, Deployment
from benchmarks.runner.image import build_agent_image
from benchmarks.runner.restored.verification import qualified_task
from benchmarks.walkthrough.traffic import expected_usage_answer, sources


@dataclass(frozen=True)
class Retry:
    """An immutable original read-only question and its verified repair."""

    frame: dict[str, object]
    repair: Path
    action: str = "Retry question"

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
                    MODEL_PORT,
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


@dataclass(frozen=True)
class RecallRetry:
    """Retry one observed question with a bounded recall policy on an isolated copy."""

    frame: dict[str, object]
    original_task: Path
    finding: dict[str, str]
    expected_answer: str
    top_k: int = 1
    limit: int = 8
    action: str = "Repair recall (top_k = 1)"
    follow_up: str | None = None

    def run(self, deployment: Deployment) -> tuple[str, ...]:
        """Retry and continue the conversation on the same isolated state."""
        original = read(self.original_task)
        inventory = read(self.original_task.parent / "inventory.json")
        request_id = uuid4().hex
        recall = {
            **record(self.frame["recall"]),
            "top_k": self.top_k,
            "limit": self.limit,
        }
        frame = {**self.frame, "request_id": request_id, "recall": recall}
        qualified_task(frame)
        frames = [frame]
        if self.follow_up is not None:
            follow_up = {
                **self.frame,
                "request_id": uuid4().hex,
                "task_id": "repair-follow-up",
                "session_id": "repair-follow-up",
                "question": self.follow_up,
                "recall": recall,
            }
            qualified_task(follow_up)
            frames.append(follow_up)
        checkpoint = text(original["checkpoint_sha256"])
        plan = {
            "checkpoints": {
                "control": {
                    "directory": str(self.original_task.parent / "native"),
                    "sha256": checkpoint,
                }
            },
            "workload_sha256": inventory["workload_sha256"],
            "records": len(record(inventory["records"])),
        }
        with TemporaryDirectory(prefix="memory-usage-retry-") as directory:
            scratch = Path(directory)
            image = build_agent_image(scratch)
            owner = deployment.journal(f"usage_retry_{request_id[:16]}")
            canary = scratch / "run"
            canary.mkdir()
            with owner.owner():
                runs, _, _ = execute(
                    plan,
                    "control",
                    image,
                    canary,
                    owner.attempt,
                    MODEL_PORT,
                    owner.directory / "retry.json",
                    {
                        "records": plan["records"],
                        "comparison": {
                            "task_entry_points_sha256": inventory[
                                "points_sha256"
                            ]
                        },
                    },
                    tuple(frames),
                    None,
                    None,
                )
            save_private(
                owner.directory / "retry-origin.json",
                {
                    "original": self.frame["request_id"],
                    "retry": runs[0].request_id,
                },
            )
        return tuple(run.answer for run in runs)


def available_usage_retries(
    owner: Owner, directory: Path
) -> dict[str, RecallRetry]:
    """Offer one scoped recall retry for each exact Memory Usage Finding."""
    findings = [
        finding
        for finding in map(record, items(owner.api("findings")["findings"]))
        if finding["check_name"] == "Memory Usage"
    ]
    entries = {}
    for original in (directory / "origin/tasks").glob("*/original-task.json"):
        task = read(original)
        frame = record(task["frame"])
        scenario = sources().get(text(frame["history_id"]))
        follow_up = scenario.repair_follow_up if scenario is not None else None
        expected_answer = expected_usage_answer(text(frame["history_id"]))
        if expected_answer is None:
            continue
        recall = record(frame["recall"])
        top_k, limit = recall["top_k"], recall["limit"]
        if (
            frame["remember_input"]
            or type(top_k) is not int
            or type(limit) is not int
            or top_k < 1
            or (top_k == 1 and limit == 1)
        ):
            continue
        start = record(task["start"])
        run = owner.api(f"runs/{start['source_id']}/{task['run_id']}")
        contexts = {
            text(record(context)["event_id"])
            for context in map(record, items(run["contexts"]))
        }
        matching = [
            finding
            for finding in findings
            if record(finding["subject"])["event_id"] in contexts
            and record(finding["subject"])["source_id"] == start["source_id"]
        ]
        if len(matching) == 1:
            finding = matching[0]
            incomplete_context = limit < top_k
            incomplete_recall = top_k == 1 and limit > 1
            repair_top_k = 1
            repair_limit = limit
            action = "Repair recall (top_k = 1)"
            if incomplete_context:
                repair_top_k = top_k
                repair_limit = top_k
                action = f"Repair context (limit = {top_k})"
            elif incomplete_recall:
                repair_top_k = 2
                action = "Repair recall (top_k = 2)"
            entries[text(frame["request_id"])] = RecallRetry(
                frame,
                original,
                {
                    "id": text(finding["id"]),
                    "revision": text(finding["revision"]),
                },
                expected_answer,
                top_k=repair_top_k,
                limit=repair_limit,
                action=action,
                follow_up=follow_up,
            )
    return entries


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
