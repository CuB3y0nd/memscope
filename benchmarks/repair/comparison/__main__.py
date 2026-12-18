"""Evaluate state correction and the approved behavior goal in one paired run."""

import argparse
import json
import os
import subprocess
import sys
from contextlib import suppress
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.repair.comparison.enrollment import Arm, Enrollment
from benchmarks.repair.comparison.plan import (
    BehaviorGoal,
    checkpoint,
    state_reference,
    verify_checkpoints,
    verify_task,
    write_recovery_inputs,
)
from benchmarks.repair.usage import record_usage
from benchmarks.runner.image import build_agent_image
from benchmarks.runner.journal import comparison_journals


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
        image = build_agent_image(scratch)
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
    if verification is None:
        raise RuntimeError("No paired verification result was retained")
    verdict = verification["outcome"]
    print(f"Development verification: {verdict}.", flush=True)
    return 0 if verdict == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
