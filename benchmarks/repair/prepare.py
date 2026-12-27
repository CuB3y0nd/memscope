"""Seal a real native checkpoint, or prepare its one-edit treatment."""

import json
import sys
from contextlib import closing, nullcontext, suppress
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
from memscope import MemScope
from memscope_runner.fields import record, text
from memscope_runner.protection import protection_socket
from memscope_runner.worker import read, save_private
from qdrant_client import QdrantClient

from benchmarks.inputs import read_conversation
from benchmarks.repair.comparison.evidence import (
    confirmed_replacement,
    register_original,
)
from benchmarks.repair.comparison.plan import frozen_comparison
from benchmarks.repair.native_writes import replay_writes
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
    store: Memory,
    protection: _ProtectedIntake | None = None,
) -> None:
    """Keep the native task process separate from the owner and its approvals."""
    history = read_conversation(source)
    binding = WorkloadBinding(
        sha256(source.read_bytes()).hexdigest(),
        "controlled_native_updates"
        if traffic.native_writes
        else "controlled_extraction"
        if traffic.extraction
        else "conversation",
        history.history_id,
        tuple(
            dict.fromkeys(session.session_id for session in history.sessions)
        ),
        "llama.cpp",
    )
    models = verify_models(base_url)
    frames = traffic.frames(history)
    history_db = scratch / "history.sqlite"
    session_db = scratch / "sessions.sqlite"

    def seal(directory: Path) -> dict[str, object]:
        """Capture only while the owner has not sent the next input."""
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
            )
            if traffic.protect_replies
            else nullcontext(None)
        ) as protection_path,
        (
            replay_writes(store, journal, traffic.native_writes)
            if traffic.native_writes
            else nullcontext(None)
        ) as apply_write,
    ):

        def before(frame: dict[str, object]) -> None:
            identity = text(frame["request_id"])
            directory = output / "tasks" / identity
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            packet_dirs[identity] = directory
            if apply_write is not None:
                apply_write(frame)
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
                points = read_points(store, binding.scope, with_vectors=True)
                save_private(
                    directory / "dependencies.json",
                    {
                        "models": exchanges,
                        "tool_enabled": False,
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
    exported = journal.export(output / "journal.json")
    rows = exported["events"]
    journal.require_drained(reports)
    if not rows:
        raise ValueError("No committed original observations are available")
    for frame in frames:
        directory = packet_dirs[text(frame["request_id"])]
        if (directory / "held.json").is_file() or not (
            directory / "dependencies.json"
        ).is_file():
            continue
        inventory = read(directory / "inventory.json")
        digest = text(inventory["baseline_sha256"])
        try:
            entry = retain_original_task(
                journal.reader(),
                journal.capture["execution"]["id"],
                journal.capture["backend"]["id"],
                frame,
                exported,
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
    inventory = seal(output)
    if traffic.extraction is not None:
        traffic.extraction.verify_commit(record(inventory["records"]))
    _register_checkpoint(journal, output, inventory, rows)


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
    if journal.reader()("events")["events"]:
        raise ValueError("Use an empty Journal for this run")
    output.mkdir(mode=0o700)
    if action == "capture" and traffic is None:
        raise ValueError("Live capture requires an admitted replay")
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
                    assert traffic is not None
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
                    # Opening Mem0 initializes payload indexes. Keep one
                    # owner connection so checkpoint reads do not repeat
                    # those native mutations between application writes.
                    with (
                        (
                            closing(protection.client(port))
                            if protection is not None
                            else nullcontext(None)
                        ) as admin,
                        closing(
                            connect_store(
                                scratch / "history.sqlite",
                                url,
                                port,
                                COLLECTION,
                                qdrant=admin,
                            )
                        ) as store,
                    ):
                        _ingest(
                            source,
                            output,
                            journal,
                            scratch,
                            url,
                            port,
                            traffic,
                            store,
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
                journal.export(output / "journal.json")
        raise
    finally:
        save_private(
            output / "execution.json",
            {
                "action": action,
                "elapsed_ns": monotonic_ns() - started,
            },
        )
