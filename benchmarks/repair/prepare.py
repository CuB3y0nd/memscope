"""Seal a real ingestion-only checkpoint, or prepare its one-edit treatment."""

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

from benchmark_agent.memory.store import connect_store
from benchmark_agent.model.inventory import verify_models
from journal_evidence import journal_reader
from memscope import MemScope
from qdrant_client import QdrantClient

from benchmarks.application import ingestion_requests
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import record, text
from benchmarks.inputs.prepared import read_prepared
from benchmarks.repair.comparison.evidence import (
    confirmed_replacement,
    register_original,
    retain_native_journal,
)
from benchmarks.repair.comparison.plan import frozen_comparison
from benchmarks.repair.seed import controlled_extractions
from benchmarks.repair.traffic import Traffic, send_frames
from benchmarks.runner.image import ROOT
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.paired import (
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
    traffic: Traffic | None,
    calls: list[dict[str, object]],
    protection: _ProtectedIntake | None = None,
) -> None:
    """Keep the native task process separate from the owner and its approvals."""
    history, task = read_prepared(source)
    if task is not None:
        raise ValueError(
            "A recovery checkpoint requires an ingestion-only history"
        )
    binding = WorkloadBinding(
        sha256(source.read_bytes()).hexdigest(),
        "original_history_prefix"
        if traffic is None or not traffic.controlled
        else "seeded_extraction_control",
        history.history_id,
        tuple(session.session_id for session in history.sessions),
        "llama.cpp",
    )
    models = verify_models(base_url)
    frames = (
        list(ingestion_requests(history))
        if traffic is None
        else traffic.frames(history)
    )
    history_db = scratch / "history.sqlite"
    if protection is not None:
        # The owner creates both Mem0 collections before admitting a client
        # that can update points but cannot create or delete collections.
        with (
            closing(protection.client(port)) as bootstrap,
            closing(
                connect_store(
                    history_db, base_url, port, COLLECTION, qdrant=bootstrap
                )
            ),
        ):
            pass
    endpoint = (
        controlled_extractions(base_url, traffic.turns, calls)
        if traffic and traffic.controlled
        else nullcontext(base_url)
    )
    with endpoint as provider:
        responses = send_frames(
            [
                sys.executable,
                str(ROOT / "examples/benchmark-agent/run.py"),
                "--history-db",
                str(history_db),
                "--collection",
                COLLECTION,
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
                "MEMSCOPE_MODEL_URL": provider,
                "QDRANT_PORT": str(port),
            },
            directory=scratch,
            frames=frames,
            transcript=traffic.transcript if traffic else None,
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
    with (
        (
            closing(protection.client(port))
            if protection is not None
            else nullcontext(None)
        ) as admin,
        closing(
            connect_store(history_db, base_url, port, COLLECTION, qdrant=admin)
        ) as store,
    ):
        points = read_points(store, binding.scope, with_vectors=True)
        captured = datetime.now(UTC).isoformat()
        artifact = capture_pair(
            store,
            output / "native",
            binding,
            port,
            base_url=base_url,
            snapshot_api_key=protection.admin_key
            if protection is not None
            else None,
        )
    values = bodies(points)
    if not values or (
        traffic is not None
        and traffic.controlled
        and sorted(values.values())
        != sorted(m for _, m in traffic.turns if m is not None)
    ):
        raise ValueError(
            "The native inventory does not contain the expected write"
        )
    save_private(
        output / "inventory.json",
        {
            "baseline_sha256": artifact.sha256,
            "workload_sha256": binding.history_sha256,
            "points_sha256": points_digest(points),
            "records": values,
            "models": models,
        },
    )
    register_original(journal, artifact, COLLECTION, values, captured, rows)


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
    calls: list[dict[str, object]] = []
    started = monotonic_ns()
    try:
        with TemporaryDirectory(prefix="memscope-ingest-") as temp:
            scratch = Path(temp)
            config, master = (
                write_native_auth(scratch)
                if traffic is not None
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
                                scratch, master, seconds=600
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
                        calls,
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
                "seeded": traffic is not None and traffic.controlled,
                "elapsed_ns": monotonic_ns() - started,
                "model_calls": calls
                if traffic is not None and traffic.controlled
                else None,
            },
        )
