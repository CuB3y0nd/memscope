"""Seal a real native checkpoint, or prepare its one-edit treatment."""

import json
import sys
from collections.abc import Iterator
from contextlib import closing, contextmanager, nullcontext, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns
from typing import Literal
from urllib.error import HTTPError
from urllib.parse import urlsplit

from benchmark_agent.memory.store import Memory, connect_store
from benchmark_agent.model.inventory import verify_models
from journal_evidence import journal_reader
from memscope import MemScope
from memscope_runner.fields import record, text
from memscope_runner.protection import protection_socket
from memscope_runner.worker import read, save_private
from qdrant_client import QdrantClient

from benchmarks.inputs.prepared import read_prepared
from benchmarks.repair.comparison.evidence import (
    confirmed_replacement,
    register_original,
    retain_native_journal,
)
from benchmarks.repair.comparison.plan import frozen_comparison
from benchmarks.repair.original import retain_original_task
from benchmarks.repair.traffic import Traffic, send_frames
from benchmarks.runner.image import ROOT
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.paired import (
    PairedSnapshot,
    WorkloadBinding,
    capture_pair,
    restore_pair,
)
from benchmarks.runner.mem0.qdrant import (
    COLLECTION,
    issue_recall_credential,
    require_port,
    vector_store,
    write_native_auth,
)
from benchmarks.runner.mem0.replacement import (
    bodies,
    points_digest,
    read_points,
)
from benchmarks.runner.model_recording import record_model_calls
from benchmarks.runner.replay_state import (
    memory_history_state,
    native_state,
    session_state,
)
from benchmarks.runner.restored.responses import correlate


@dataclass(frozen=True)
class _ProtectedIntake:
    """Distinct native authority for the owner and the ordinary replay process."""

    admin_key: str = field(repr=False)
    application_credential: Path

    def client(self, port: int) -> QdrantClient:
        """Keep the master key on the snapshot owner side of the replay."""
        return QdrantClient(
            host="127.0.0.1",
            port=port,
            https=False,
            api_key=self.admin_key,
            trust_env=False,
            check_compatibility=False,
        )


def _ingest(
    source: Path,
    output: Path,
    journal: AttemptJournal,
    scratch: Path,
    base_url: str,
    port: int,
    traffic: Traffic,
    protection: _ProtectedIntake | None = None,
) -> None:
    """Keep the native task process separate from the owner and its approvals."""
    history, task = read_prepared(source)
    binding = WorkloadBinding(
        sha256(source.read_bytes()).hexdigest(),
        (
            "controlled_extraction"
            if traffic.extraction
            else "conversation"
            if traffic.live
            else "original_history_prefix"
        ),
        history.history_id,
        tuple(session.session_id for session in history.sessions),
        "llama.cpp",
    )
    models = verify_models(base_url)
    frames = traffic.frames(history, task)
    history_db = scratch / "history.sqlite"
    session_db = scratch / "sessions.sqlite"

    @contextmanager
    def native() -> Iterator[Memory]:
        with (
            (
                closing(protection.client(port))
                if protection is not None
                else nullcontext(None)
            ) as admin,
            closing(
                connect_store(
                    history_db, base_url, port, COLLECTION, qdrant=admin
                )
            ) as store,
        ):
            yield store

    if protection is not None:
        # Only the owner creates collections on the original isolated Target.
        with native():
            pass

    def seal(directory: Path) -> dict[str, object]:
        """Capture only while the owner has not sent the next input."""
        with native() as store:
            points = read_points(store, binding.scope, with_vectors=True)
            captured = datetime.now(UTC).isoformat()
            artifact = capture_pair(
                store,
                directory / "native",
                binding,
                port,
                base_url=base_url,
                snapshot_api_key=protection.admin_key
                if protection is not None
                else None,
                session_db=session_db,
            )
        inventory: dict[str, object] = {
            "baseline_sha256": artifact.sha256,
            "workload_sha256": binding.history_sha256,
            "points_sha256": points_digest(points),
            "records": bodies(points),
            "models": models,
            "captured_at": captured,
        }
        save_private(directory / "inventory.json", inventory)
        return inventory

    packet_dirs: dict[str, Path] = {}
    with (
        record_model_calls(
            require_port(urlsplit(base_url).port),
            controlled_reply=traffic.extraction.reply
            if traffic.extraction
            else None,
        ) as (
            model_url,
            recording,
        ),
        (
            protection_socket(
                scratch,
                journal.capture["backend"]["id"],
                journal.capture["execution"]["id"],
                traffic.protection_check,
            )
            if traffic.protection_check is not None
            else nullcontext(None)
        ) as protection_path,
    ):

        def before(frame: dict[str, object]) -> None:
            identity = text(frame["request_id"])
            directory = (
                output if task is not None else output / "tasks" / identity
            )
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            packet_dirs[identity] = directory
            seal(directory)
            recording.begin()

        def after(frame: dict[str, object], result: dict[str, object]) -> None:
            directory = packet_dirs[text(frame["request_id"])]
            try:
                exchanges = recording.end()
                if "held" in result:
                    save_private(
                        directory / "held.json",
                        {"frame": frame, **record(result["held"])},
                    )
                inventory = read(directory / "inventory.json")
                before_ids = set(record(inventory["records"]))
                with native() as store:
                    points = read_points(
                        store, binding.scope, with_vectors=True
                    )
                save_private(
                    directory / "dependencies.json",
                    {
                        "models": exchanges,
                        "tool_enabled": traffic.sandbox is not None,
                        "post": native_state(points, before_ids),
                        "memory_history": memory_history_state(
                            history_db, before_ids
                        ),
                        "session": session_state(
                            session_db, binding.scope, text(frame["session_id"])
                        ),
                    },
                )
            except (OSError, ValueError) as error:
                save_private(
                    directory / "original-task-gap.json", {"detail": str(error)}
                )

        responses = send_frames(
            [
                sys.executable,
                str(ROOT / "examples/benchmark-agent/run.py"),
                "--history-db",
                str(history_db),
                "--collection",
                COLLECTION,
                "--session-db",
                str(session_db),
                *(
                    ["--sandbox-socket", str(traffic.sandbox)]
                    if traffic.sandbox
                    else []
                ),
                *(
                    [
                        "--native-credential",
                        str(protection.application_credential),
                    ]
                    if protection is not None
                    else []
                ),
                "--capture-completion-output",
                str(scratch / "capture-completion.json"),
            ],
            environment={
                "MEM0_DIR": str(scratch),
                "MEM0_TELEMETRY": "false",
                "OPENAI_AGENTS_DISABLE_TRACING": "1",
                "MEMSCOPE_URL": journal.origin,
                "MEMSCOPE_SDK_TOKEN": journal.capture["sdk"]["token"],
                "MEMSCOPE_MODEL_URL": model_url,
                "QDRANT_PORT": str(port),
                **(
                    {"MEMSCOPE_PROTECTION_SOCKET": str(protection_path)}
                    if protection_path is not None
                    else {}
                ),
            },
            directory=scratch,
            frames=frames,
            transcript=traffic.transcript,
            before_task=before,
            after_task=after,
        )
    completion = scratch / "capture-completion.json"
    reports = (
        record(json.loads(completion.read_bytes()))
        if completion.is_file()
        else {}
    )
    if reports:
        save_private(output / completion.name, reports)
    correlate(responses, tuple(text(frame["request_id"]) for frame in frames))
    rows = retain_native_journal(journal, output / "journal.json")
    if set(reports) != {
        journal.capture[role]["id"] for role in ("backend", "execution")
    } or any(
        report["delivery"] != "drained"
        or report["earlier_epochs_omitted"]
        or any(
            report[key] != "0"
            for key in ("known_lost", "unconfirmed", "unsettled")
        )
        for report in map(record, reports.values())
    ):
        raise ValueError("The source ingestion has incomplete capture")
    if not rows:
        raise ValueError("No committed original observations are available")
    observed = read(output / "journal.json")
    for frame in frames:
        if frame["operation"] != "task":
            continue
        directory = packet_dirs[text(frame["request_id"])]
        if (directory / "held.json").is_file() or not (
            directory / "dependencies.json"
        ).is_file():
            continue
        inventory = read(directory / "inventory.json")
        digest = text(inventory["baseline_sha256"])
        try:
            entry = retain_original_task(
                journal_reader(journal.port, journal.read_token),
                journal.capture["execution"]["id"],
                journal.capture["backend"]["id"],
                frame,
                observed,
                digest,
                directory / "original-task.json",
                read(directory / "dependencies.json"),
            )
        except (HTTPError, KeyError, TypeError, ValueError) as error:
            save_private(
                directory / "original-task-gap.json",
                {
                    "reason": "The original task could not be qualified",
                    "detail": str(error),
                },
            )
        else:
            _register_checkpoint(journal, directory, inventory, [entry])
    if task is None:
        inventory = seal(output)
        if traffic.extraction is not None:
            traffic.extraction.verify_commit(record(inventory["records"]))
        _register_checkpoint(journal, output, inventory, rows)
    elif not (output / "original-task.json").is_file():
        _register_checkpoint(
            journal, output, read(output / "inventory.json"), rows
        )


def _register_checkpoint(
    journal: AttemptJournal,
    directory: Path,
    inventory: dict[str, object],
    rows: list[dict[str, object]],
) -> None:
    """Attach the exact captured checkpoint to its observed Journal cut."""
    register_original(
        journal,
        PairedSnapshot(
            directory / "native", text(inventory["baseline_sha256"])
        ),
        COLLECTION,
        {
            key: text(value)
            for key, value in record(inventory["records"]).items()
        },
        text(inventory["captured_at"]),
        rows,
    )


def _treatment(
    source: Path,
    output: Path,
    journal: AttemptJournal,
    scratch: Path,
    base_url: str,
    port: int,
) -> None:
    """Restore the approved original, replace once and seal the actual effect."""
    frozen, comparison = frozen_comparison(source)
    inventory = record(frozen["inventory"])
    binding = comparison.baseline.verified_manifest()["workload"]
    if inventory["models"] != verify_models(base_url):
        raise ValueError(
            "The comparison requires the same pinned model artifacts"
        )
    sdk = MemScope(url=journal.origin, token=journal.capture["sdk"]["token"])
    backend = journal.capture["backend"]["id"]
    try:
        with restore_pair(
            comparison.baseline,
            binding,
            scratch=scratch,
            base_url=base_url,
            qdrant_port=port,
        ) as store:
            if (
                not sdk.wait_until_ready(3)
                or sdk.instrument(store) is not store
                or sdk.source_of(store) != backend
            ):
                raise ValueError("Native mutation capture is unavailable")
            before = read_points(store, binding.scope, with_vectors=True)
            if points_digest(before) != inventory["points_sha256"]:
                raise ValueError("The original physical inventory has changed")
            _, receipt = comparison.prepare_arm(
                "treatment",
                store,
                binding,
                before,
                output / "native",
                port,
                base_url,
            )
    finally:
        completion = sdk.finish()
    mutation = confirmed_replacement(
        journal, completion, comparison, output / "journal.json"
    )
    comparison.baseline.verified_manifest()
    save_private(
        output / "prepared.json",
        {
            **receipt,
            "mutation_event": mutation["event_id"],
            "journal_sha256": sha256(
                (output / "journal.json").read_bytes()
            ).hexdigest(),
            "treatment_sha256": sha256(
                (output / "native/manifest.json").read_bytes()
            ).hexdigest(),
        },
    )


def prepare(
    action: Literal["capture", "treatment"],
    source: Path,
    output: Path,
    journal: AttemptJournal,
    model_port: int,
    *,
    traffic: Traffic | None = None,
) -> None:
    """Seal one independent native checkpoint and retain any failures."""
    if not output.is_absolute() or not 0 < model_port <= 65535:
        raise ValueError(
            "Use a new absolute directory and valid loopback model port"
        )
    if journal_reader(journal.port, journal.read_token)("events")["events"]:
        raise ValueError("Use an empty Journal for this run")
    output.mkdir(mode=0o700)
    traffic = traffic or Traffic()
    started = monotonic_ns()
    try:
        with TemporaryDirectory(prefix="memscope-ingest-") as temp:
            scratch = Path(temp)
            config, master = (
                write_native_auth(scratch)
                if action == "capture"
                else (None, None)
            )
            with vector_store(scratch, auth_config=config) as (_, exposed):
                url = f"http://127.0.0.1:{model_port}/v1"
                port = require_port(exposed)
                if action == "capture":
                    protection = None
                    if config is not None and master is not None:
                        # Docker retains the read-only bind after startup. Remove
                        # the owner key file from the replay's host filesystem.
                        config.unlink()
                        protection = _ProtectedIntake(
                            master,
                            issue_recall_credential(
                                scratch, master, seconds=traffic.timeout
                            ),
                        )
                    _ingest(
                        source,
                        output,
                        journal,
                        scratch,
                        url,
                        port,
                        traffic,
                        protection,
                    )
                else:
                    _treatment(source, output, journal, scratch, url, port)
    except Exception as error:
        save_private(
            output / "failure.json",
            {"error_type": type(error).__name__, "detail": str(error)},
        )
        if not (output / "journal.json").exists():
            with suppress(Exception):
                retain_native_journal(journal, output / "journal.json")
        raise
    finally:
        save_private(
            output / "execution.json",
            {
                "action": action,
                "elapsed_ns": monotonic_ns() - started,
            },
        )
