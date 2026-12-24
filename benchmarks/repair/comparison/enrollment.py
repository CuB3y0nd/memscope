"""Bind independent state and behavior checks to the real subjects in one trial."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from memscope_runner.fields import record, text
from memscope_runner.worker import save_private
from memscope_runner.workflow.planning import Plan

from benchmarks.evaluators.review import persist_review
from benchmarks.inputs.prepared import read_prepared
from benchmarks.inputs.schema import source_date
from benchmarks.repair.comparison.execution import (
    AppliedTarget,
    execute,
    owner_connection,
    warm_models,
)
from benchmarks.repair.comparison.plan import checkpoint
from benchmarks.repair.workload import VerificationSlot
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.qdrant import COLLECTION
from benchmarks.runner.restored.launch import task_frame
from benchmarks.runner.restored.verification import CapturedRun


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
        with owner_connection(self.arm.database):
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
    """Reserve the same checks and ordered tasks for a pair or a fresh target."""

    arm: Arm
    plan: dict[str, object]
    slots: dict[str, VerificationSlot]
    frames: tuple[dict[str, object], dict[str, object]]
    original: dict[str, object] | None

    @classmethod
    def prepare(
        cls,
        binary: Path,
        arm: Arm,
        workload: dict[str, object],
        approved: Plan,
        original: dict[str, object] | None,
        target: AppliedTarget | None = None,
    ) -> "Enrollment":
        """Approve all references and reserve distinct request IDs before use."""
        artifact = checkpoint(
            workload, arm.name if target is None else "control"
        )
        binding = artifact.verified_manifest()["workload"]
        questions = (
            text(approved.proposal["affected_task"]),
            text(approved.proposal["normal_task"]),
        )
        provenance: dict[str, object] = {
            "kind": "Excerpt",
            "origin": "Verified user input for the reviewed write",
            "excerpt": approved.source,
        }
        affected, normal = (
            task_frame(uuid4().hex, binding.scope, question, index)
            for index, question in enumerate(questions)
        )
        if original is not None:
            frame = record(original["frame"])
            affected = {**frame, "request_id": affected["request_id"]}
            # The normal probe starts in a different session with the same
            # business clock and native recall policy as the affected task.
            for field in ("reference_date", "recall"):
                if field in frame:
                    normal[field] = frame[field]
                else:
                    normal.pop(field, None)
        elif binding.ingestion_policy in {
            "conversation",
            "controlled_extraction",
        }:
            # Newly proposed probes use the close of this simulated conversation.
            # It is the same declared clock in both arms and the fresh recheck.
            history, _ = read_prepared(Path(text(workload["admitted_input"])))
            last = history.sessions[-1]
            if day := source_date(
                last.messages[-1].original_time or last.original_time
            ):
                affected["reference_date"] = day
                normal["reference_date"] = day
        with owner_connection(arm.database):
            slots = {
                "state": VerificationSlot.approve(
                    binary,
                    "effective_state",
                    arm.journal.capture["backend"]["id"],
                    [text(approved.review["state_reference"])],
                    provenance,
                )
            }
            for slot, question, expectation in (
                ("behavior", questions[0], "affected_expectation"),
                ("regression", questions[1], "normal_expectation"),
            ):
                slots[slot] = VerificationSlot.approve(
                    binary,
                    "task_behavior",
                    arm.journal.capture["execution"]["id"],
                    [question, text(approved.review[expectation])],
                    provenance,
                )
        return cls(
            arm,
            {
                "checkpoint_sha256": artifact.sha256
                if target is None
                else target.verify(),
                "native_scope": COLLECTION,
                "task": affected,
                "state": slots["state"].plan(),
                "behavior": slots["behavior"].plan(),
                "regression": {
                    "task": normal,
                    "behavior": slots["regression"].plan(),
                },
            },
            slots,
            (affected, normal),
            original,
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
        target: AppliedTarget | None = None,
    ) -> tuple[CapturedRun, Review]:
        """Run the ordinary application, then request each scoped independent check."""
        arm = self.arm
        arm.directory.mkdir(mode=0o700)
        warm_models(port)
        with owner_connection(arm.database):
            runs, subject, inventory = execute(
                workload,
                arm.name,
                image,
                scratch,
                arm.journal,
                port,
                arm.directory / "journal.json",
                expected,
                self.frames,
                self.original,
                target,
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
