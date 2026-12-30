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

from memscope_runner.fields import items, record, text
from memscope_runner.worker import dispatch, save_private
from memscope_runner.workflow.planning import Plan

from benchmarks.repair.comparison.enrollment import Arm, Enrollment
from benchmarks.repair.comparison.plan import write_recovery_inputs
from benchmarks.repair.usage import record_usage
from benchmarks.repair.workload import qualifies_repair
from benchmarks.runner.image import build_agent_image
from benchmarks.runner.journal import comparison_journals
from benchmarks.runner.restored.launch import WorkloadTimedOut
from benchmarks.runner.restored.verification import IncompleteCapture


@dataclass(frozen=True)
class ExperimentOwner:
    """Use the existing owner connection on each scoped Journal."""

    binary: Path
    id: str
    finding: tuple[str, str]

    def call(
        self,
        action: str,
        data: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Bind the immutable comparison to its privately provisioned Journals."""
        params: object
        if action == "admit":
            finding = {"id": self.finding[0], "revision": self.finding[1]}
            params = {
                "plan": data,
                "finding": finding,
                "task_pointer": "/question",
            }
        elif action == "answer_sources":
            params = {"id": self.id, **record(data)}
        elif action == "bind":
            params = {"id": self.id, "binding": data}
        elif action == "publish":
            params = {"id": self.id, "recovery_task_text": "/question"}
        elif action == "report_stops":
            params = {
                "id": self.id,
                "release_task_text": "/question",
                "release_affected_inputs": os.environ.get(
                    "MEMSCOPE_RELEASE_AFFECTED_INPUTS"
                )
                == "1",
            }
        elif action == "read":
            params = self.id
        else:
            raise ValueError("Unknown comparison operation")
        connections = {
            "MEMSCOPE_TREATMENT_DATABASE_URL": os.environ[
                "MEMSCOPE_RESTORED_DATABASE"
            ],
        }
        connections["MEMSCOPE_FINDING_DATABASE_URL"] = os.environ[
            "MEMSCOPE_FINDING_DATABASE_URL"
        ]
        return dispatch(
            self.binary,
            "experiment",
            {"method": action, "params": params},
            database=os.environ["MEMSCOPE_EVALUATION_DATABASE"],
            connections=connections,
        )


def _execute_arms(
    arms: tuple[Arm, Arm],
    plan: dict[str, object],
    owner: ExperimentOwner,
    port: int,
    plan_digest: str,
    approved: Plan,
    reports: dict[str, dict[str, object]],
    original: dict[str, object] | None,
    output: Path,
) -> None:
    enrolled = [
        Enrollment.prepare(owner.binary, arm, plan, approved, original)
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
                "behavior_goal": "recovery",
                **{entry.arm.name: entry.plan for entry in enrolled},
            },
        )
        save_private(output / "admission.json", {"experiment_id": owner.id})
        observed = []
        for entry in enrolled:
            try:
                observed.append(
                    entry.execute(
                        owner.binary,
                        plan,
                        image,
                        scratch,
                        port,
                        plan_digest,
                        reports[entry.arm.name],
                    )
                )
            except IncompleteCapture:
                dispatch(
                    owner.binary,
                    "experiment",
                    {
                        "method": "stop_execution",
                        "params": {
                            "id": owner.id,
                            "finding": {
                                "id": owner.finding[0],
                                "revision": owner.finding[1],
                            },
                            "reason": f"{entry.arm.name}_capture_incomplete",
                        },
                    },
                    database=os.environ["MEMSCOPE_FINDING_DATABASE_URL"],
                )
                raise
        (left, control), (right, treatment) = observed
        if (
            left.request_id == right.request_id
            or left.run_id == right.run_id
            or not left.producer_ids.isdisjoint(right.producer_ids)
        ):
            raise ValueError(
                "The two isolated attempts do not have distinct evidence"
            )
        # The parent waits for this receipt before sending either answer for review.
        sources = owner.call(
            "answer_sources",
            {
                "control_job": control.jobs["behavior"][1]["job_id"],
                "treatment_job": treatment.jobs["behavior"][1]["job_id"],
            },
        )
        save_private(output / "answer-sources.json", sources)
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
    reports, approved, original = write_recovery_inputs(plan)
    finding = (text(approved.finding["id"]), text(approved.finding["revision"]))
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
        Path(os.environ["MEMSCOPE_WORKER"]), str(uuid4()), finding
    )
    failure = None
    timed_out = False
    verification = None
    try:
        _execute_arms(
            arms,
            plan,
            owner,
            args.port,
            digest,
            approved,
            reports,
            original,
            args.output,
        )
        verification = owner.call("read")
        if original is not None:
            verification["original_task"] = original["start"]
        stops = items(owner.call("report_stops")["reasons"])
        if stops:
            verification["stops"] = stops
            if qualifies_repair(verification["outcome"]) or any(
                stop
                in ("comparison_use_unverified", "normal_task_use_unverified")
                for stop in stops
            ):
                verification["outcome"] = "inconclusive"
        else:
            publication = owner.call("publish")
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
        timed_out = isinstance(error, WorkloadTimedOut)
        raise
    finally:
        # Preserve the original failure even if admission never committed.
        if verification is None and failure is not None:
            with suppress(ValueError, RuntimeError, subprocess.SubprocessError):
                verification = owner.call("read")
        save_private(
            args.output / "verification.json",
            {
                "experiment_id": owner.id,
                "plan_sha256": digest,
                "verification": verification,
                "failure": failure,
                "timed_out": timed_out,
            },
        )
    if verification is None:
        raise RuntimeError("No paired verification result was retained")
    verdict = verification["outcome"]
    print(f"Development verification: {verdict}.", flush=True)
    return 0 if qualifies_repair(verdict) else 1


if __name__ == "__main__":
    raise SystemExit(main())
