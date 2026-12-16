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
from urllib.parse import quote, urlencode
from uuid import uuid4

from benchmark_agent.profile import PROFILE
from httpx import Client
from journal_evidence import journal_reader, save_journal

from benchmarks.evaluators.journal import save_private, spec
from benchmarks.evaluators.review import persist_review
from benchmarks.inputs.json_fields import items, record, text
from runner.experiments.checkpoint_evidence import (
    ObservedCheckpoint,
    register_checkpoint,
    retain_checkpoint,
)
from runner.experiments.cold_copy import _COLLECTION, _vector_store
from runner.experiments.experiment_plan import (
    BehaviorGoal,
    checkpoint,
    state_reference,
    verify_checkpoints,
    verify_task,
    write_recovery_inputs,
)
from runner.model import ROOT, build_reference_image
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
) -> tuple[tuple[CapturedRun, ...], dict[str, object], list[str]]:
    artifact = checkpoint(plan, arm)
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
    attempt = directory / arm
    native = attempt / "native"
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
    canary = attempt / "host-only"
    canary.touch()
    _warm_models(port)
    reader = journal_reader(journal.port, journal.read_token)
    sources = (
        journal.capture["backend"]["id"],
        journal.capture["execution"]["id"],
    )
    observed: ObservedCheckpoint | None = None

    def before_tasks(raw: bytes) -> None:
        nonlocal observed
        observed = retain_checkpoint(
            raw,
            output.parent,
            _COLLECTION,
            manifest["workload"].scope,
            approved,
        )

    def retain_completion(completion: dict[str, object]) -> None:
        save_private(output.with_name("capture-completion.json"), completion)

    try:
        with _vector_store(
            attempt,
            confined=True,
            snapshot=artifact.directory / "collection.snapshot",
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
    artifact.verified_manifest()
    if observed is None:
        raise ValueError("The owner did not receive the before-task checkpoint")
    captured = runs[0]
    subject, contents = register_checkpoint(
        observed, journal, captured, artifact.directory / "manifest.json"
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
class ApprovedCheck:
    """One approved rule and immutable input bound before Target dispatch."""

    rule: dict[str, object]
    data: dict[str, object]
    reference: tuple[str, ...]

    def pending(
        self, binary: Path, subject: dict[str, object], actual: str | list[str]
    ) -> tuple[dict[str, object], dict[str, object]]:
        """Check the exact observed subject against the previously approved input."""
        registration = spec(
            binary,
            "run",
            "-",
            data={
                "rule": self.rule,
                "subject": subject,
                "reference": {"kind": "Reuse", "data": self.data},
                "expected_input": None,
                "confirm_applicability": True,
                "request_id": str(uuid4()),
            },
        )
        pending = spec(
            binary, "pending", "--job-id", text(registration["job_id"])
        )
        (predicate,) = map(record, items(pending["requests"]))
        if (
            pending["subject"] != subject
            or pending["rule"] != self.rule
            or pending["data"] != self.data
            or predicate["actual"] != actual
            or predicate["evidence"] != list(self.reference)
        ):
            raise ValueError(
                "The check did not select the approved, observed operands"
            )
        return registration, pending


def _approve(
    binary: Path,
    name: str,
    file: str,
    source: str,
    reference: list[str],
    public_source: dict[str, object] | None = None,
) -> ApprovedCheck:
    """Freeze the scope, rule revision and independent text before any task."""
    rule = spec(
        binary,
        "approve",
        str(ROOT / "benchmarks/rules" / file),
        "--rule",
        name,
        "--source",
        source,
        "--basis",
        "Independent state and behavior verification plan.",
        *(
            ("--private", "--allow-attestation")
            if public_source is None
            else ()
        ),
    )
    data = spec(
        binary,
        "freeze-reference"
        if public_source is None
        else "freeze-comparison-reference",
        "-",
        data={
            "rule": rule,
            "texts": reference,
            "source": public_source
            if public_source is not None
            else {
                "kind": "Attestation",
                "note": "Independently reviewed development workload.",
            },
        },
    )
    return ApprovedCheck(rule, data, tuple(reference))


@dataclass(frozen=True)
class Arm:
    """Keep each attempt's identity and approval credentials on the owner side."""

    name: str
    journal: AttemptJournal
    database: str
    directory: Path


@dataclass(frozen=True)
class Review:
    """A pending independent check tied to exactly one arm and slot."""

    arm: Arm
    slot: str
    registration: dict[str, object]
    pending: dict[str, object]

    def save_result(self, binary: Path) -> dict[str, object]:
        """Persist the decision and read it back before Journal teardown."""
        output = self.arm.directory / f"{self.slot}-review.json"
        with _owner_connection(self.arm.database):
            persist_review(
                binary,
                self.registration,
                self.pending,
                output,
                sys.stdin.buffer,
            )
        return record(record(json.loads(output.read_bytes()))["result"])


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


def _slot(check: ApprovedCheck) -> dict[str, object]:
    """Send only the independently approved rule and input revisions."""
    return {"rule": check.rule, "reference": check.data}


def _execute_arms(
    arms: tuple[Arm, Arm],
    plan: dict[str, object],
    owner: ExperimentOwner,
    port: int,
    plan_digest: str,
    task_reference: list[str],
    current_state: list[str],
    reports: dict[str, dict[str, object]],
    behavior_goal: BehaviorGoal,
    public_source: dict[str, object] | None = None,
) -> None:
    binary = owner.binary
    normal = (
        record(plan["regression"])
        if behavior_goal is BehaviorGoal.RECOVERY
        else None
    )
    normal_question = text(normal["question"]) if normal is not None else None
    rules: dict[str, dict[str, ApprovedCheck]] = {}
    for arm in arms:
        with _owner_connection(arm.database):
            rules[arm.name] = {
                "state": _approve(
                    binary,
                    "effective_state",
                    "effective-state.mspec",
                    arm.journal.capture["backend"]["id"],
                    current_state,
                    public_source,
                ),
                "behavior": _approve(
                    binary,
                    "task_behavior",
                    "task-behavior.mspec",
                    arm.journal.capture["execution"]["id"],
                    task_reference,
                    public_source,
                ),
            }
            if normal is not None:
                rules[arm.name]["regression"] = _approve(
                    binary,
                    "task_behavior",
                    "task-behavior.mspec",
                    arm.journal.capture["execution"]["id"],
                    list(map(text, items(normal["reference"]))),
                    public_source,
                )
    attempts: dict[str, tuple[CapturedRun, ...]] = {}
    reviews = []
    with TemporaryDirectory(prefix="native-verification-") as temporary:
        scratch = Path(temporary)
        image = build_reference_image(scratch)
        approved_arms: dict[str, object] = {}
        request_ids: dict[str, tuple[str, ...]] = {}
        for arm in arms:
            artifact = checkpoint(plan, arm.name)
            manifest = artifact.verified_manifest()
            request_id = uuid4().hex
            requests: tuple[str, ...] = (
                (request_id,)
                if normal_question is None
                else (request_id, uuid4().hex)
            )
            request_ids[arm.name] = requests
            approved_arms[arm.name] = {
                "checkpoint_sha256": artifact.sha256,
                "native_scope": _COLLECTION,
                "task": task_frame(
                    request_id,
                    manifest["workload"].scope,
                    text(plan["question"]),
                ),
                "state": _slot(rules[arm.name]["state"]),
                "behavior": _slot(rules[arm.name]["behavior"]),
                "regression": {
                    "task": task_frame(
                        requests[1],
                        manifest["workload"].scope,
                        normal_question,
                        1,
                    ),
                    "behavior": _slot(rules[arm.name]["regression"]),
                }
                if normal_question is not None
                else None,
            }
        prior = record(reports["control"]["comparison"])
        owner.call(
            "admit",
            {
                "id": owner.id,
                "comparison_sha256": prior["plan_sha256"],
                "baseline_sha256": prior["baseline_sha256"],
                "image_sha256": image,
                "behavior_goal": behavior_goal.value,
                **approved_arms,
            },
        )
        for arm in arms:
            arm.directory.mkdir(mode=0o700)
            with _owner_connection(arm.database):
                runs, subject, inventory = _execute(
                    plan,
                    arm.name,
                    image,
                    scratch,
                    arm.journal,
                    port,
                    arm.directory / "journal.json",
                    reports[arm.name],
                    request_ids[arm.name],
                    normal_question,
                )
                captured = runs[0]
                subjects: dict[
                    str, tuple[dict[str, object], str | list[str]]
                ] = {
                    "state": (subject, inventory),
                    "behavior": (
                        {
                            "source_id": arm.journal.capture["execution"]["id"],
                            "event_id": captured.result_event_id,
                        },
                        captured.answer,
                    ),
                }
                result_runs = {"state": captured, "behavior": captured}
                if len(runs) == 2:
                    result_runs["regression"] = runs[1]
                    subjects["regression"] = (
                        {
                            "source_id": arm.journal.capture["execution"]["id"],
                            "event_id": runs[1].result_event_id,
                        },
                        runs[1].answer,
                    )
                for slot, (event, actual) in subjects.items():
                    registration, pending = rules[arm.name][slot].pending(
                        binary, event, actual
                    )
                    save_private(
                        arm.directory / f"{slot}-check.json",
                        {
                            "plan_sha256": plan_digest,
                            "image": image,
                            "request_id": result_runs[slot].request_id,
                            "run_id": result_runs[slot].run_id,
                            "registration": registration,
                            "pending": pending,
                        },
                    )
                    reviews.append(Review(arm, slot, registration, pending))
            attempts[arm.name] = runs
        left, right = attempts["control"][0], attempts["treatment"][0]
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
                f"{review.arm.name} {review.slot}" for review in reviews
            ),
            flush=True,
        )
        verified: dict[str, dict[str, object]] = {arm.name: {} for arm in arms}
        for review in reviews:
            result = review.save_result(binary)
            slots = verified[review.arm.name]
            slots[f"{review.slot}_check_id"] = result["check_id"]
            if len(slots) == len(rules[review.arm.name]):
                owner.call(
                    "bind",
                    {
                        "arm": review.arm.name,
                        "capture_completion": attempts[review.arm.name][
                            0
                        ].capture_completion,
                        **slots,
                    },
                )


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
            reference,
            current_state,
            reports,
            behavior_goal,
            public_source,
        )
        verification = owner.call("read")
        if verification["outcome"] == "passed" and finding is not None:
            save_private(
                args.output / "publication.json",
                owner.call("publish", recovery_task_text=recovery_task_text),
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
