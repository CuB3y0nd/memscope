"""Evaluate state correction and the approved behavior goal in one paired run."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns
from typing import BinaryIO
from urllib.parse import quote, urlencode
from uuid import uuid4

from benchmark_agent.profile import PROFILE
from httpx import Client
from journal_evidence import journal_reader, save_journal
from memscope_runner.storage import cold_manifest

from benchmarks.evaluators.journal import save_private
from benchmarks.evaluators.review import persist_review
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.repair.usage import record_usage
from benchmarks.repair.workload import VerificationSlot
from runner.experiments.checkpoint_evidence import (
    ObservedCheckpoint,
    register_checkpoint,
    retain_checkpoint,
)
from runner.experiments.cold_copy import _BUDGET, _COLLECTION, _vector_store
from runner.experiments.experiment_plan import (
    BehaviorGoal,
    checkpoint,
    state_reference,
    verify_checkpoints,
    verify_task,
    write_recovery_inputs,
)
from runner.model import build_reference_image
from runner.restored.acceptance import (
    AttemptJournal,
    CapturedRun,
    comparison_journals,
    verify_restored_capture,
)
from runner.restored.launch import task_frame


@contextmanager
def _owner_connection(variable: str) -> Iterator[None]:
    """Supply only the current disposable Journal's credentials to owner commands."""
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = os.environ[variable]
    try:
        yield
    finally:
        if previous is None:
            del os.environ["DATABASE_URL"]
        else:
            os.environ["DATABASE_URL"] = previous


def _warm_models(port: int) -> None:
    """Load both local models without submitting any workload content."""
    with Client(
        base_url=f"http://127.0.0.1:{port}", timeout=45, trust_env=False
    ) as client:
        loaded = {
            entry["id"]
            for entry in map(
                record,
                items(
                    record(client.get("/v1/models").raise_for_status().json())[
                        "data"
                    ]
                ),
            )
            if record(entry["status"])["value"] == "loaded"
        }
        for role in ("embedding", "answer"):
            name = PROFILE[role]["name"]
            if name in loaded:
                continue
            client.post("/models/load", json={"model": name}).raise_for_status()


@dataclass(frozen=True)
class AppliedDemo:
    """A stopped demo and its post-commit native inventory, held exclusively."""

    state: Path
    manifest: Path
    points_sha256: str

    def verify(self) -> str:
        """Reject a changed deployment before running any fresh tasks."""
        contents = self.manifest.read_bytes()
        if cold_manifest(self.state, byte_limit=_BUDGET) != contents:
            raise ValueError("The stopped demo changed after application")
        return sha256(contents).hexdigest()


def _execute(
    plan: dict[str, object],
    arm: str,
    image: str,
    directory: Path,
    journal: AttemptJournal,
    port: int,
    output: Path,
    approved: dict[str, object],
    requests: tuple[str, ...],
    normal_question: str | None,
    demo: AppliedDemo | None,
) -> tuple[tuple[CapturedRun, ...], dict[str, object], list[str]]:
    artifact = checkpoint(plan, arm if demo is None else "control")
    manifest = artifact.verified_manifest()
    if (
        manifest["workload"].history_sha256 != plan["workload_sha256"]
        or manifest.get("entity_index") is not None
    ):
        raise ValueError(
            "The checkpoint is outside this approved workload and native profile"
        )
    count = plan["records"]
    if type(count) is not int or count <= 0:
        raise ValueError(
            "An independently verified inventory count is required"
        )
    started = monotonic_ns()
    attempt = directory / arm if demo is None else demo.state
    native = attempt / "native"
    snapshot = None
    if demo is None:
        native.mkdir(parents=True)
        history = shutil.copyfile(
            artifact.directory / "history.sqlite", native / "history.sqlite"
        )
        if (
            sha256(history.read_bytes()).hexdigest()
            != manifest["files"]["sqlite"]["sha256"]
        ):
            raise ValueError(
                "The staged SQLite file differs from the approved checkpoint"
            )
        snapshot = artifact.directory / "collection.snapshot"
    else:
        demo.verify()
    canary = directory / f"{arm}-host-only"
    canary.touch()
    reader = journal_reader(journal.port, journal.read_token)
    sources = (
        journal.capture["backend"]["id"],
        journal.capture["execution"]["id"],
    )
    observed: ObservedCheckpoint | None = None
    measured: dict[str, object] = {
        "storage": "copy" if demo is None else "applied_demo"
    }

    def before_tasks(raw: bytes) -> None:
        nonlocal observed
        observed = retain_checkpoint(
            raw,
            output.parent,
            _COLLECTION,
            manifest["workload"].scope,
            approved,
        )
        measured["ready_ns"] = monotonic_ns() - started

    def retain_completion(completion: dict[str, object]) -> None:
        save_private(output.with_name("capture-completion.json"), completion)

    try:
        with _vector_store(
            attempt,
            confined=True,
            snapshot=snapshot,
        ) as (vector_container, _):
            runs = verify_restored_capture(
                image,
                vector_container,
                native,
                _COLLECTION,
                manifest["workload"].scope,
                text(plan["question"]),
                None,
                canary,
                port,
                journal,
                live_embeddings=True,
                expected_records=count,
                before_tasks=before_tasks,
                request_ids=requests,
                normal_question=normal_question,
                retain_capture_completion=retain_completion,
                retain_usage=lambda calls: measured.update(
                    {"model_calls": calls}
                ),
            )
    except (
        RuntimeError,
        OSError,
        AssertionError,
        LookupError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        failure: dict[str, object] = {
            "error_type": type(error).__name__,
            "detail": str(error),
        }
        if isinstance(error, subprocess.CalledProcessError) and isinstance(
            error.stderr, bytes
        ):
            failure["stderr"] = error.stderr[-8192:].decode(errors="replace")
        if isinstance(error, subprocess.CalledProcessError) and isinstance(
            error.stdout, bytes
        ):
            failure["stdout"] = error.stdout[-8192:].decode(errors="replace")
        save_private(output.with_name("failure.json"), failure)
        with suppress(Exception):
            save_journal(reader, *sources, None, output)
        raise
    finally:
        measured["elapsed_ns"] = monotonic_ns() - started
        save_private(output.with_name("execution.json"), measured)
    artifact.verified_manifest()
    if observed is None:
        raise ValueError("The owner did not receive the before-task checkpoint")
    captured = runs[0]
    subject, contents = register_checkpoint(
        observed,
        journal,
        captured,
        artifact.directory / "manifest.json" if demo is None else demo.manifest,
    )
    exported = save_journal(
        journal_reader(journal.port, journal.read_token),
        journal.capture["backend"]["id"],
        journal.capture["execution"]["id"],
        captured.run_id,
        output,
    )
    if (
        exported is None
        or exported["result"]["event_id"] != captured.result_event_id
    ):
        raise ValueError(
            "Journal export did not retain the verified terminal event"
        )
    if len(runs) == 2:
        normal = runs[1]
        through = text(
            record(json.loads(output.read_text(encoding="utf-8")))["through"]
        )
        source = quote(sources[1], safe="")
        run = quote(normal.run_id, safe="")
        followup = reader(
            f"runs/{source}/{run}?{urlencode({'through': through})}"
        )
        if (
            followup["source_id"] != sources[1]
            or followup["result"]["event_id"] != normal.result_event_id
        ):
            raise ValueError(
                "Journal export did not retain the normal task terminal"
            )
        save_private(output.with_name("normal-run.json"), followup)
    return runs, subject, contents


@dataclass(frozen=True)
class Arm:
    """Keep each attempt's identity and approval credentials on the owner side."""

    name: str
    journal: AttemptJournal
    database: str
    directory: Path


@dataclass(frozen=True)
class Review:
    """Review one execution using its actual observation and immutable input."""

    arm: Arm
    completion: dict[str, object]
    jobs: dict[str, tuple[dict[str, object], dict[str, object]]]

    def binding(self, binary: Path, reviewer: BinaryIO) -> dict[str, object]:
        """Persist each independent decision before binding its exact result."""
        bound: dict[str, object] = {
            "arm": self.arm.name,
            "capture_completion": self.completion,
        }
        with _owner_connection(self.arm.database):
            for slot, (registration, pending) in self.jobs.items():
                output = self.arm.directory / f"{slot}-review.json"
                persist_review(binary, registration, pending, output, reviewer)
                result = record(
                    record(json.loads(output.read_bytes()))["result"]
                )
                bound[f"{slot}_check_id"] = result["check_id"]
        return bound


@dataclass(frozen=True)
class Enrollment:
    """Reserve the same checks and ordered tasks for a pair or a fresh demo."""

    arm: Arm
    plan: dict[str, object]
    slots: dict[str, VerificationSlot]
    requests: tuple[str, ...]
    normal: str | None

    @classmethod
    def prepare(
        cls,
        binary: Path,
        arm: Arm,
        workload: dict[str, object],
        state: list[str],
        provenance: dict[str, object] | None,
        demo: AppliedDemo | None = None,
    ) -> "Enrollment":
        """Approve all references and reserve distinct request IDs before use."""
        artifact = checkpoint(workload, arm.name if demo is None else "control")
        scope = artifact.verified_manifest()["workload"].scope
        tasks = [workload]
        if workload.get("regression") is not None:
            tasks.append(record(workload["regression"]))
        questions = [text(task["question"]) for task in tasks]
        frames = [
            task_frame(uuid4().hex, scope, question, index)
            for index, question in enumerate(questions)
        ]
        with _owner_connection(arm.database):
            slots = {
                "state": VerificationSlot.approve(
                    binary,
                    "effective_state",
                    arm.journal.capture["backend"]["id"],
                    state,
                    provenance,
                )
            }
            for slot, task in zip(
                ("behavior", "regression")[: len(tasks)], tasks, strict=True
            ):
                slots[slot] = VerificationSlot.approve(
                    binary,
                    "task_behavior",
                    arm.journal.capture["execution"]["id"],
                    list(map(text, items(task["reference"]))),
                    provenance,
                )
        normal = questions[1] if len(questions) == 2 else None
        return cls(
            arm,
            {
                "checkpoint_sha256": artifact.sha256
                if demo is None
                else demo.verify(),
                "native_scope": _COLLECTION,
                "task": frames[0],
                "state": slots["state"].plan(),
                "behavior": slots["behavior"].plan(),
                "regression": {
                    "task": frames[1],
                    "behavior": slots["regression"].plan(),
                }
                if normal is not None
                else None,
            },
            slots,
            tuple(frame["request_id"] for frame in frames),
            normal,
        )

    def execute(
        self,
        binary: Path,
        workload: dict[str, object],
        image: str,
        scratch: Path,
        port: int,
        digest: str,
        expected: dict[str, object],
        demo: AppliedDemo | None = None,
    ) -> tuple[CapturedRun, Review]:
        """Run the ordinary application, then request each scoped independent check."""
        arm = self.arm
        arm.directory.mkdir(mode=0o700)
        _warm_models(port)
        with _owner_connection(arm.database):
            runs, subject, inventory = _execute(
                workload,
                arm.name,
                image,
                scratch,
                arm.journal,
                port,
                arm.directory / "journal.json",
                expected,
                self.requests,
                self.normal,
                demo,
            )
            jobs = {}
            for slot, approved in self.slots.items():
                run = runs[1] if slot == "regression" else runs[0]
                observed = (
                    subject
                    if slot == "state"
                    else {
                        "source_id": arm.journal.capture["execution"]["id"],
                        "event_id": run.result_event_id,
                    }
                )
                registration, pending = approved.pending(
                    binary,
                    observed,
                    inventory if slot == "state" else run.answer,
                )
                save_private(
                    arm.directory / f"{slot}-check.json",
                    {
                        "plan_sha256": digest,
                        "image": image,
                        "request_id": run.request_id,
                        "run_id": run.run_id,
                        "registration": registration,
                        "pending": pending,
                    },
                )
                jobs[slot] = (registration, pending)
        return runs[0], Review(arm, runs[0].capture_completion, jobs)


@dataclass(frozen=True)
class ExperimentOwner:
    """Use the existing owner connection on each scoped Journal."""

    binary: Path
    id: str
    finding: tuple[str, str] | None = None

    def call(
        self,
        action: str,
        data: dict[str, object] | None = None,
        *,
        recovery_task_text: str | None = None,
    ) -> dict[str, object]:
        """Persist or read the experiment through the local Core command."""
        if action == "admit" and self.finding is not None:
            arguments = [
                str(self.binary),
                "experiment",
                "admit-for-finding",
                *self.finding,
            ]
        else:
            arguments = [str(self.binary), "experiment", action]
        if action != "admit":
            arguments.append(self.id)
        if data is not None:
            arguments.append("-")
        if recovery_task_text is not None:
            arguments.extend(("--recovery-task-text", recovery_task_text))
        environment = {
            "DATABASE_URL": os.environ["MEMSCOPE_EVALUATION_DATABASE"],
            "MEMSCOPE_TREATMENT_DATABASE_URL": os.environ[
                "MEMSCOPE_RESTORED_DATABASE"
            ],
        }
        if self.finding is not None:
            environment["MEMSCOPE_FINDING_DATABASE_URL"] = os.environ[
                "MEMSCOPE_FINDING_DATABASE_URL"
            ]
        result = subprocess.run(
            arguments,
            env=environment,
            input=json.dumps(data, ensure_ascii=False)
            if data is not None
            else None,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        if result.returncode:
            raise RuntimeError(
                f"Experiment {action} failed: {result.stderr.strip()[-2048:]}"
            )
        return record(json.loads(result.stdout))


def _execute_arms(
    arms: tuple[Arm, Arm],
    plan: dict[str, object],
    owner: ExperimentOwner,
    port: int,
    plan_digest: str,
    current_state: list[str],
    reports: dict[str, dict[str, object]],
    behavior_goal: BehaviorGoal,
    public_source: dict[str, object] | None = None,
) -> None:
    enrolled = [
        Enrollment.prepare(
            owner.binary, arm, plan, current_state, public_source
        )
        for arm in arms
    ]
    with TemporaryDirectory(prefix="native-verification-") as temporary:
        scratch = Path(temporary)
        image = build_reference_image(scratch)
        prior = record(reports["control"]["comparison"])
        owner.call(
            "admit",
            {
                "id": owner.id,
                "comparison_sha256": prior["plan_sha256"],
                "baseline_sha256": prior["baseline_sha256"],
                "image_sha256": image,
                "behavior_goal": behavior_goal.value,
                **{entry.arm.name: entry.plan for entry in enrolled},
            },
        )
        (left, control), (right, treatment) = [
            entry.execute(
                owner.binary,
                plan,
                image,
                scratch,
                port,
                plan_digest,
                reports[entry.arm.name],
            )
            for entry in enrolled
        ]
        if (
            left.request_id == right.request_id
            or left.run_id == right.run_id
            or not left.producer_ids.isdisjoint(right.producer_ids)
        ):
            raise ValueError(
                "The two isolated attempts do not have distinct evidence"
            )
    print(
        "Supply independent reviews in this order: "
        + ", ".join(
            f"{review.arm.name} {slot}"
            for review in (control, treatment)
            for slot in review.jobs
        ),
        flush=True,
    )
    for review in (control, treatment):
        owner.call("bind", review.binding(owner.binary, sys.stdin.buffer))


def main() -> int:
    """Keep outcome verification outside the confined application process."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = args.plan.read_bytes()
    plan = record(json.loads(source))
    reference = list(map(text, items(plan["reference"])))
    if not reference or not all(ref.strip() for ref in reference):
        parser.error("A frozen independent reference is required")
    public = plan.get("origin_finding")
    recovery_task_text = None
    if public is None:
        behavior_goal = verify_task(plan)
        reports = verify_checkpoints(plan)
        current_state = state_reference(plan, reports)
        finding = None
        public_source = None
    else:
        reports, current_state = write_recovery_inputs(plan)
        behavior_goal = BehaviorGoal.RECOVERY
        origin = record(public)
        finding = (text(origin["id"]), text(origin["revision"]))
        public_source = record(origin["reference_source"])
        if "recovery_task_text" in origin:
            recovery_task_text = text(origin["recovery_task_text"])
    if (
        checkpoint(plan, "control").sha256
        == checkpoint(plan, "treatment").sha256
    ):
        parser.error(
            "Supply both independently verified task-entry checkpoints"
        )
    if not args.output.is_absolute():
        parser.error("The output must be a new absolute directory")
    journals = comparison_journals()
    args.output.mkdir(mode=0o700)
    arms = (
        Arm(
            "control",
            journals[0],
            "MEMSCOPE_EVALUATION_DATABASE",
            args.output / "control",
        ),
        Arm(
            "treatment",
            journals[1],
            "MEMSCOPE_RESTORED_DATABASE",
            args.output / "treatment",
        ),
    )
    digest = sha256(source).hexdigest()
    owner = ExperimentOwner(
        Path(os.environ["MEMSCOPE_CLI"]), str(uuid4()), finding
    )
    failure = None
    verification = None
    try:
        _execute_arms(
            arms,
            plan,
            owner,
            args.port,
            digest,
            current_state,
            reports,
            behavior_goal,
            public_source,
        )
        verification = owner.call("read")
        if verification["outcome"] == "passed" and finding is not None:
            publication = owner.call(
                "publish", recovery_task_text=recovery_task_text
            )
            save_private(args.output / "publication.json", publication)
            for arm in arms:
                record_usage(
                    owner.binary,
                    os.environ["MEMSCOPE_FINDING_DATABASE_URL"],
                    args.output / arm.name / "execution.json",
                    {"kind": arm.name, "experiment": publication["reference"]},
                )
    except Exception as error:
        failure = str(error)
        raise
    finally:
        # Preserve the original failure even if admission never committed.
        if verification is None and failure is not None:
            with suppress(RuntimeError, subprocess.SubprocessError):
                verification = owner.call("read")
        save_private(
            args.output / "verification.json",
            {
                "experiment_id": owner.id,
                "plan_sha256": digest,
                "verification": verification,
                "failure": failure,
            },
        )
    assert verification is not None
    verdict = verification["outcome"]
    print(f"Development verification: {verdict}.", flush=True)
    return 0 if verdict == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
