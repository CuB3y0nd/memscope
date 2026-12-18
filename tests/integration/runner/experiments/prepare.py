"""Seal a real ingestion-only checkpoint, or prepare its one-edit treatment."""

import argparse
import json
import subprocess
import sys
from contextlib import closing, nullcontext, suppress
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns
from typing import Literal

from backends.mem0.suite.snapshots.paired import (
    WorkloadBinding,
    capture_pair,
    restore_pair,
)
from backends.mem0.suite.snapshots.replacement import (
    bodies,
    points_digest,
    read_points,
)
from benchmark_agent.memory.store import connect_store
from benchmark_agent.model.inventory import verify_models
from journal_evidence import journal_reader
from memscope import MemScope

from benchmarks.application import ingestion_requests
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import record, text
from benchmarks.inputs.prepared import read_prepared
from runner.experiments.checkpoint_evidence import (
    confirmed_replacement,
    register_original,
    retain_native_journal,
)
from runner.experiments.cold_copy import (
    _COLLECTION,
    _require_port,
    _vector_store,
)
from runner.experiments.experiment_plan import frozen_comparison
from runner.fixture.extraction import seeded_extraction
from runner.model import ROOT
from runner.restored.acceptance import AttemptJournal
from runner.restored.responses import correlate


def _ingest(
    source: Path,
    output: Path,
    journal: AttemptJournal,
    scratch: Path,
    base_url: str,
    port: int,
    seed: str | None,
    calls: list[dict[str, object]],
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
        if seed is None
        else "seeded_extraction_control",
        history.history_id,
        tuple(session.session_id for session in history.sessions),
        "llama.cpp",
    )
    models = verify_models(base_url)
    frames = list(ingestion_requests(history))
    history_db = scratch / "history.sqlite"
    if seed is not None and (
        len(frames) != 1 or len(history.sessions[0].messages) != 1
    ):
        raise ValueError("Seed one synthetic operator note only")
    endpoint = (
        seeded_extraction(
            base_url, history.sessions[0].messages[0].content, seed, calls
        )
        if seed is not None
        else nullcontext(base_url)
    )
    with endpoint as provider:
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "examples/benchmark-agent/run.py"),
                "--history-db",
                str(history_db),
                "--collection",
                _COLLECTION,
                "--capture-completion-output",
                str(scratch / "capture-completion.json"),
            ],
            cwd=scratch,
            env={
                "MEM0_DIR": str(scratch),
                "MEM0_TELEMETRY": "false",
                "MEMSCOPE_URL": journal.origin,
                "MEMSCOPE_SDK_TOKEN": journal.capture["sdk"]["token"],
                "MEMSCOPE_MODEL_URL": provider,
                "QDRANT_PORT": str(port),
            },
            input=b"".join(
                (json.dumps(frame, ensure_ascii=False) + "\n").encode()
                for frame in frames
            ),
            stdout=subprocess.PIPE,
            check=False,
            timeout=480,
        )
    completion = scratch / "capture-completion.json"
    reports = (
        record(json.loads(completion.read_bytes()))
        if completion.is_file()
        else {}
    )
    if reports:
        save_private(output / completion.name, reports)
    result.check_returncode()
    correlate(
        result.stdout, tuple(text(frame["request_id"]) for frame in frames)
    )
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
    with closing(
        connect_store(history_db, base_url, port, _COLLECTION)
    ) as store:
        points = read_points(store, binding.scope, with_vectors=True)
        captured = datetime.now(UTC).isoformat()
        artifact = capture_pair(
            store, output / "native", binding, port, base_url=base_url
        )
    values = bodies(points)
    if not values or (seed is not None and list(values.values()) != [seed]):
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
    register_original(journal, artifact, _COLLECTION, values, captured, rows)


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
    seed: str | None = None,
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
            with _vector_store(scratch) as (_, exposed):
                url = f"http://127.0.0.1:{model_port}/v1"
                port = _require_port(exposed)
                if action == "capture":
                    _ingest(
                        source, output, journal, scratch, url, port, seed, calls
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
                "seeded": seed is not None,
                "elapsed_ns": monotonic_ns() - started,
                "model_calls": calls if seed is not None else None,
            },
        )


def main() -> None:
    """Use a fresh Journal and native environment for each owner-authorized step."""
    from transport.http import BASE_URL, CAPTURE, READ_TOKEN

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "treatment"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    journal = AttemptJournal(BASE_URL, READ_TOKEN, CAPTURE)
    prepare(args.action, args.source, args.output, journal, args.port)


if __name__ == "__main__":
    main()
