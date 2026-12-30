"""Run one paused question against a verified repair in a disposable clone."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from memscope_runner.fields import items, record, text
from memscope_runner.repair import stopped_target
from memscope_runner.worker import read, save_private

from benchmarks.repair.comparison.execution import AppliedTarget, execute
from benchmarks.runner.deployment import MODEL_PORT, Deployment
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
                {
                    "original": self.frame["request_id"],
                    "retry": run.request_id,
                    "comparison": text(
                        record(
                            read(self.repair / "pair/publication.json")[
                                "reference"
                            ]
                        )["id"]
                    ),
                },
            )
        return run.answer


@dataclass(frozen=True, slots=True)
class VersionFinding:
    """A published Finding with the exact reviewed write's native identity."""

    reference: tuple[str, str]
    source: str
    native_id: str
    scope: str
    lifecycle: str
    position: str
    body_sha256: str

    @classmethod
    def for_write(
        cls, finding: dict[str, object], entry: dict[str, object]
    ) -> VersionFinding | None:
        """Reduce one authorized observation to the same proof as the SDK."""
        subject = record(finding["subject"])
        event = record(entry["observation"])
        payload = record(event["payload"])
        if (
            event["event_id"] != subject["event_id"]
            or entry["source_id"] != subject["source_id"]
            or payload.get("kind") != "mutation"
            or payload.get("change") != "write"
            or not isinstance(receipt := payload.get("native_write"), dict)
            or not isinstance(body := payload.get("text"), str)
        ):
            return None
        return cls(
            (text(finding["id"]), text(finding["revision"])),
            text(subject["source_id"]),
            text(payload["native_id"]),
            text(receipt["native_scope"]),
            text(receipt["scope_lifecycle"]),
            text(receipt["position"]),
            sha256(body.encode()).hexdigest(),
        )

    def matches(self, planned: dict[str, object]) -> bool:
        """Match the actual checked version, including its body and lifecycle."""
        revision = record(planned["revision"])
        return (
            self.source == planned["source_id"]
            and self.native_id == planned["native_id"]
            and self.scope == revision["native_scope"]
            and self.lifecycle == revision["scope_lifecycle"]
            and self.position == revision["position"]
            and self.body_sha256 == planned["body_sha256"]
        )


@dataclass(frozen=True, slots=True)
class HeldQuestion:
    """One locally held task and any Findings confirmed for its planned use."""

    frame: dict[str, object]
    findings: tuple[tuple[str, str], ...]
    retryable: bool


def held_questions(
    directory: Path, published: tuple[VersionFinding, ...]
) -> dict[str, HeldQuestion]:
    """Retain confirmed links and reconcile exact unchecked versions."""
    paused = {}
    for path in (directory / "origin/tasks").glob("*/held.json"):
        held = read(path)
        known = {
            (text(ref["id"]), text(ref["revision"]))
            for ref in map(record, items(held["findings"]))
        }
        unchecked = list(map(record, items(held.get("unreviewed", []))))
        confirmed = {
            hit.reference
            for hit in published
            if any(hit.matches(row) for row in unchecked)
        }
        status = held["status"]
        all_bound = all(
            any(hit.matches(row) for hit in published) for row in unchecked
        )
        flagged = all_bound and (
            status == "memory_review_pending"
            or (
                status == "memory_review_waiting"
                and bool(unchecked)
                and not known
            )
        )
        frame = record(held["frame"])
        paused[path.parent.name] = HeldQuestion(
            frame,
            tuple(sorted(known | confirmed)),
            flagged and not frame["remember_input"],
        )
    return paused


def available_retries(
    directory: Path,
    verified: dict[tuple[str, str], Path],
    published: tuple[VersionFinding, ...] = (),
) -> dict[str, Retry]:
    """Bind a held question only to one verified copy covering all its findings."""
    entries = {}
    for request, held in held_questions(directory, published).items():
        if held.retryable and held.findings:
            copies = {verified.get(finding) for finding in held.findings}
            if len(copies) == 1 and None not in copies:
                (repair,) = copies
                assert repair is not None
                entries[request] = Retry(held.frame, repair)
    return entries
