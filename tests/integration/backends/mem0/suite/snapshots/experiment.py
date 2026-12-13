"""Evaluate state correction and normal behavior in one approved paired run."""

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
from uuid import uuid4

from httpx import Client
from journal_evidence import journal_reader, save_journal
from replay.profile import PROFILE
from runner.model import ROOT, build_reference_image
from runner.restored.acceptance import (
    AttemptJournal,
    CapturedRun,
    comparison_journals,
    verify_restored_capture,
)

from benchmarks.evaluators.journal import save_private, spec
from benchmarks.evaluators.review import persist_review
from benchmarks.inputs.json_fields import items, record, text
from suite.snapshots.checkpoint_evidence import (
    ObservedCheckpoint,
    register_checkpoint,
    retain_checkpoint,
)
from suite.snapshots.cold_copy import _COLLECTION, _vector_store
from suite.snapshots.experiment_outcomes import EXPECTED, verify_outcomes
from suite.snapshots.regression_plan import (
    checkpoint,
    state_reference,
    verify_checkpoints,
    verify_task,
)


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
        answer = PROFILE["answer"]
        client.post(
            "/api/embed",
            json={"model": PROFILE["embedding"]["tag"], "input": ""},
        ).raise_for_status()
        response = client.post(
            "/api/chat",
            json={
                "model": answer["tag"],
                "messages": [],
                "stream": False,
                "think": False,
                "options": dict(answer["options"]),
            },
        )
        response.raise_for_status()
        if response.json().get("done_reason") != "load":
            raise ValueError(
                "The provider did not acknowledge a content-free model load"
            )


def _execute(
    plan: dict[str, object],
    arm: str,
    image: str,
    directory: Path,
    journal: AttemptJournal,
    port: int,
    output: Path,
    approved: dict[str, object],
) -> tuple[CapturedRun, dict[str, object], list[str]]:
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

    try:
        with _vector_store(
            attempt,
            confined=True,
            snapshot=artifact.directory / "collection.snapshot",
        ) as (vector_container, _):
            captured = verify_restored_capture(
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
    subject, contents = register_checkpoint(observed, journal, captured)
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
    return captured, subject, contents


@dataclass(frozen=True)
class ApprovedCheck:
    """One approved rule and immutable input bound before Target dispatch."""

    rule: dict[str, object]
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
                "reference": {
                    "kind": "New",
                    "texts": list(self.reference),
                    "source": {"kind": "Attestation"},
                },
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
        "--private",
        "--allow-attestation",
    )
    return ApprovedCheck(rule, tuple(reference))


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


def _execute_arms(
    arms: tuple[Arm, Arm],
    plan: dict[str, object],
    binary: Path,
    port: int,
    plan_digest: str,
    normal_reference: list[str],
    current_state: list[str],
    reports: dict[str, dict[str, object]],
    outcomes: dict[str, dict[str, str | None]],
    checks: dict[str, dict[str, object]],
) -> None:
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
                ),
                "behavior": _approve(
                    binary,
                    "task_behavior",
                    "task-behavior.mspec",
                    arm.journal.capture["execution"]["id"],
                    normal_reference,
                ),
            }
    attempts = []
    reviews = []
    with TemporaryDirectory(prefix="native-verification-") as temporary:
        scratch = Path(temporary)
        image = build_reference_image(scratch)
        for arm in arms:
            arm.directory.mkdir(mode=0o700)
            with _owner_connection(arm.database):
                captured, subject, inventory = _execute(
                    plan,
                    arm.name,
                    image,
                    scratch,
                    arm.journal,
                    port,
                    arm.directory / "journal.json",
                    reports[arm.name],
                )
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
                for slot, (event, actual) in subjects.items():
                    registration, pending = rules[arm.name][slot].pending(
                        binary, event, actual
                    )
                    save_private(
                        arm.directory / f"{slot}-check.json",
                        {
                            "plan_sha256": plan_digest,
                            "image": image,
                            "request_id": captured.request_id,
                            "run_id": captured.run_id,
                            "registration": registration,
                            "pending": pending,
                        },
                    )
                    reviews.append(Review(arm, slot, registration, pending))
            attempts.append(captured)
        left, right = attempts
        if (
            left.request_id == right.request_id
            or left.run_id == right.run_id
            or not left.producer_ids.isdisjoint(right.producer_ids)
        ):
            raise ValueError(
                "The two isolated attempts do not have distinct evidence"
            )
        print(
            "Supply independent reviews for control state, control behavior, treatment state and treatment behavior.",
            flush=True,
        )
        for review in reviews:
            result = review.save_result(binary)
            outcomes[review.arm.name][review.slot] = text(result["outcome"])
            checks[review.arm.name][review.slot] = result["check_id"]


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
    verify_task(plan)
    reports = verify_checkpoints(plan)
    if (
        checkpoint(plan, "control").sha256
        == checkpoint(plan, "treatment").sha256
    ):
        parser.error(
            "Supply both independently verified task-entry checkpoints"
        )
    if not args.output.is_absolute():
        parser.error("The output must be a new absolute directory")
    current_state = state_reference(plan, reports)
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
    outcomes: dict[str, dict[str, str | None]] = {
        arm: dict.fromkeys(slots) for arm, slots in EXPECTED.items()
    }
    checks: dict[str, dict[str, object]] = {arm: {} for arm in EXPECTED}
    failure = None
    try:
        _execute_arms(
            arms,
            plan,
            Path(os.environ["MEMSCOPE_CLI"]),
            args.port,
            digest,
            reference,
            current_state,
            reports,
            outcomes,
            checks,
        )
    except Exception as error:
        failure = str(error)
        raise
    finally:
        save_private(
            args.output / "verification.json",
            {
                "plan_sha256": digest,
                "expected": EXPECTED,
                "outcomes": outcomes,
                "checks": checks,
                "failure": failure,
                "screen": "inconclusive"
                if failure
                else verify_outcomes(outcomes),
            },
        )
    verdict = verify_outcomes(outcomes)
    print(f"Development verification: {verdict}.", flush=True)
    return 0 if verdict == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
