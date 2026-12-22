"""Run a task on an independently restored copy and capture its real evidence."""

import json
import os
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import monotonic_ns
from urllib.parse import quote, urlencode

from benchmark_agent.profile import PROFILE
from httpx import Client
from journal_evidence import journal_reader, save_journal
from memscope_runner.fields import items, record, text
from memscope_runner.storage import cold_manifest, seal_baseline
from memscope_runner.worker import save_private

from benchmarks.repair.comparison.evidence import (
    ObservedCheckpoint,
    register_checkpoint,
    retain_checkpoint,
)
from benchmarks.repair.comparison.plan import (
    checkpoint,
)
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.paired import SESSION_FILE
from benchmarks.runner.mem0.qdrant import COLLECTION, COPY_BUDGET, vector_store
from benchmarks.runner.restored.verification import (
    CapturedRun,
    verify_restored_capture,
)


@contextmanager
def owner_connection(variable: str) -> Iterator[None]:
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


def warm_models(port: int) -> None:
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
class AppliedTarget:
    """A stopped target and its post-commit native inventory, held exclusively."""

    state: Path
    manifest: Path
    points_sha256: str

    def verify(self) -> str:
        """Reject a changed deployment before running any fresh tasks."""
        contents = self.manifest.read_bytes()
        if cold_manifest(self.state, byte_limit=COPY_BUDGET) != contents:
            raise ValueError("The stopped target changed after application")
        return sha256(contents).hexdigest()

    @contextmanager
    def clone(self, scratch: Path) -> Iterator["AppliedTarget"]:
        """Give a read-only workload a private copy of the committed state.

        The owner holds the stopped target lock. Application session writes
        and native startup effects stay inside the attempt's copy.
        """
        expected = self.verify()
        sealed = seal_baseline(
            self.state, scratch / "baseline", byte_limit=COPY_BUDGET
        )
        if sealed.manifest_sha256 != expected:
            raise ValueError("The copy does not match the committed repair")
        try:
            with sealed.clone(scratch, byte_limit=COPY_BUDGET) as copy:
                yield AppliedTarget(
                    copy.directory,
                    sealed.directory / "manifest.json",
                    self.points_sha256,
                )
        finally:
            self.verify()


def execute(
    plan: dict[str, object],
    arm: str,
    image: str,
    directory: Path,
    journal: AttemptJournal,
    port: int,
    output: Path,
    approved: dict[str, object],
    frames: tuple[dict[str, object], ...],
    original: dict[str, object] | None,
    target: AppliedTarget | None,
) -> tuple[tuple[CapturedRun, ...], dict[str, object], list[str]]:
    """Restore one approved arm and correlate its native evidence with the real tasks."""
    artifact = checkpoint(plan, arm if target is None else "control")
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
    attempt = directory / arm if target is None else target.state
    native = attempt / "native"
    snapshot = None
    if target is None:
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
        if session := artifact.session():
            shutil.copyfile(session, native / SESSION_FILE)
    else:
        target.verify()
    canary = directory / f"{arm}-host-only"
    canary.touch()
    reader = journal_reader(journal.port, journal.read_token)
    sources = (
        journal.capture["backend"]["id"],
        journal.capture["execution"]["id"],
    )
    observed: ObservedCheckpoint | None = None
    measured: dict[str, object] = {
        "storage": "copy" if target is None else "applied_target"
    }

    def before_tasks(raw: bytes) -> None:
        nonlocal observed
        observed = retain_checkpoint(
            raw,
            output.parent,
            COLLECTION,
            manifest["workload"].scope,
            approved,
        )
        measured["ready_ns"] = monotonic_ns() - started

    def retain_completion(completion: dict[str, object]) -> None:
        save_private(output.with_name("capture-completion.json"), completion)

    try:
        with vector_store(
            attempt,
            confined=True,
            snapshot=snapshot,
        ) as (vector_container, _):
            runs = verify_restored_capture(
                image,
                vector_container,
                native,
                COLLECTION,
                manifest["workload"].scope,
                frames,
                None,
                canary,
                port,
                journal,
                live_embeddings=True,
                expected_records=count,
                before_tasks=before_tasks,
                retain_capture_completion=retain_completion,
                retain_usage=lambda calls: measured.update(
                    {"model_calls": calls}
                ),
            )
        if (
            arm == "control"
            and original is not None
            and (runs[0].model_request != original["model_request"])
        ):
            raise ValueError(
                "The restored control did not reproduce the original model request"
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
        artifact.directory / "manifest.json"
        if target is None
        else target.manifest,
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
