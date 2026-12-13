"""Check a frozen normal task on both verified native comparison states."""

import argparse
import json
import os
import shutil
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from journal_evidence import journal_reader, save_journal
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
from suite.snapshots.cold_copy import _COLLECTION, _vector_store
from suite.snapshots.paired import PairedSnapshot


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


def _checkpoint(plan: dict[str, object], arm: str) -> PairedSnapshot:
    """Admit only the exact retained native artifact for the selected arm."""
    entry = record(record(plan["checkpoints"])[arm])
    directory = Path(text(entry["directory"]))
    if not directory.is_absolute():
        raise ValueError(
            "Expected an absolute directory for the verified checkpoint"
        )
    return PairedSnapshot(directory, text(entry["sha256"]))


def _execute(
    plan: dict[str, object],
    arm: str,
    image: str,
    directory: Path,
    journal: AttemptJournal,
    port: int,
    output: Path,
) -> CapturedRun:
    artifact = _checkpoint(plan, arm)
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
    shutil.copyfile(
        artifact.directory / "history.sqlite", native / "history.sqlite"
    )
    canary = attempt / "host-only"
    canary.touch()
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
        )
    artifact.verified_manifest()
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
    return captured


def _pending_check(
    binary: Path,
    rule: dict[str, object],
    source: str,
    captured: CapturedRun,
    reference: list[str],
) -> tuple[dict[str, object], dict[str, object]]:
    """Select the correlated real answer and verify its independent frozen operands."""
    subject = {"source_id": source, "event_id": captured.result_event_id}
    registration = spec(
        binary,
        "run",
        "-",
        data={
            "rule": rule,
            "subject": subject,
            "reference": {
                "kind": "New",
                "texts": reference,
                "source": {"kind": "Attestation"},
            },
            "expected_input": None,
            "confirm_applicability": True,
            "request_id": str(uuid4()),
        },
    )
    pending = spec(binary, "pending", "--job-id", text(registration["job_id"]))
    (predicate,) = map(record, items(pending["requests"]))
    if (
        pending["subject"] != subject
        or predicate["actual"] != [captured.answer]
        or predicate["evidence"] != reference
    ):
        raise ValueError(
            "The independent check does not bind the exact recorded answer"
        )
    return registration, pending


def main() -> None:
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
    if (
        _checkpoint(plan, "control").sha256
        == _checkpoint(plan, "treatment").sha256
    ):
        parser.error(
            "Supply both independently verified task-entry checkpoints"
        )
    if not args.output.is_absolute():
        parser.error("The output must be a new absolute directory")
    args.output.mkdir(mode=0o700)
    journals = comparison_journals()
    binary = Path(os.environ["MEMSCOPE_CLI"])
    databases = ("MEMSCOPE_EVALUATION_DATABASE", "MEMSCOPE_RESTORED_DATABASE")
    with TemporaryDirectory(prefix="native-regression-") as temporary:
        scratch = Path(temporary)
        image = build_reference_image(scratch)
        rules = []
        for journal, database in zip(journals, databases, strict=True):
            with _owner_connection(database):
                rules.append(
                    spec(
                        binary,
                        "approve",
                        str(ROOT / "benchmarks/rules/task-behavior.mspec"),
                        "--rule",
                        "task_behavior",
                        "--source",
                        journal.capture["execution"]["id"],
                        "--basis",
                        "Frozen independent normal-task reference for the two approved states.",
                        "--private",
                        "--allow-attestation",
                    )
                )
        attempts = []
        for arm, journal, database, rule in zip(
            ("control", "treatment"), journals, databases, rules, strict=True
        ):
            directory = args.output / arm
            directory.mkdir(mode=0o700)
            captured = _execute(
                plan,
                arm,
                image,
                scratch,
                journal,
                args.port,
                directory / "journal.json",
            )
            with _owner_connection(database):
                registration, pending = _pending_check(
                    binary,
                    rule,
                    journal.capture["execution"]["id"],
                    captured,
                    reference,
                )
            save_private(
                directory / "check.json",
                {
                    "plan_sha256": sha256(source).hexdigest(),
                    "image": image,
                    "request_id": captured.request_id,
                    "run_id": captured.run_id,
                    "registration": registration,
                    "pending": pending,
                },
            )
            attempts.append(
                (directory, captured, database, registration, pending)
            )
        first, second = (attempt[1] for attempt in attempts)
        if (
            first.request_id == second.request_id
            or first.run_id == second.run_id
            or not first.producer_ids.isdisjoint(second.producer_ids)
        ):
            raise ValueError(
                "The two isolated attempts do not have distinct evidence"
            )
        print(
            "Both independent checks are pending. Supply the control and treatment reviews in order.",
            flush=True,
        )
        for directory, _, database, registration, pending in attempts:
            with _owner_connection(database):
                persist_review(
                    binary,
                    registration,
                    pending,
                    directory / "review.json",
                    sys.stdin.buffer,
                )
        print(
            "Both independently reviewed decisions were stored and read back.",
            flush=True,
        )


if __name__ == "__main__":
    main()
