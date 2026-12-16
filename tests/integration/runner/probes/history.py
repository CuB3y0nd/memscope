"""Seal an ingestion-only benchmark history before any downstream task."""

import argparse
import os
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from backends.mem0.suite.snapshots.paired import WorkloadBinding, capture_pair
from backends.mem0.suite.snapshots.replacement import (
    bodies,
    points_digest,
    read_points,
)
from benchmark_agent.delivery import completion_claims
from benchmark_agent.ingestion import ingest
from benchmark_agent.memory.store import Memory, open_store
from benchmark_agent.model.inventory import verify_models
from benchmark_agent.profile import model_url
from benchmark_agent.protocol import IngestRequest, parse_request
from journal_evidence import journal_reader, save_journal
from memscope import MemScope

from benchmarks.application import ingestion_requests
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.prepared import read_prepared
from benchmarks.inputs.schema import History


@contextmanager
def observed(store: Memory, output: Path) -> Iterator[None]:
    """Attach observation to a native-only benchmark step."""
    from transport.http import SOURCE_ID

    with recording(output) as sdk:
        if (
            sdk.instrument(store) is not store
            or sdk.source_of(store) != SOURCE_ID
        ):
            raise ValueError("The native source was not admitted")
        yield


@contextmanager
def recording(output: Path) -> Iterator[MemScope]:
    """Observe existing calls and require complete delivery to a disposable Journal.

    Keep the export on exceptions so failed native calls remain inspectable.
    Delivery by this client alone cannot certify coverage of other writers.
    """
    from transport.http import BASE_URL, EXECUTION_SOURCE, READ_TOKEN, SOURCE_ID
    from transport.sdk import sdk_environment

    port = urlsplit(BASE_URL).port
    if port is None:
        raise ValueError("Expected a disposable Journal")
    with sdk_environment():
        sdk = MemScope()
        try:
            if not sdk.wait_until_ready(3):
                raise ValueError("The observation sources were not admitted")
            yield sdk
        finally:
            completed = sdk.finish()
            save_private(
                output / "capture-completion.json",
                {"reports": completion_claims(completed), "issue": None},
            )
            save_journal(
                journal_reader(port, READ_TOKEN),
                SOURCE_ID,
                EXECUTION_SOURCE,
                None,
                output / "journal.json",
            )
    if not completed or any(
        source is None
        or source.delivery != "drained"
        or source.known_lost
        or source.unconfirmed
        or source.unsettled
        for source in completed.values()
    ):
        raise ValueError(
            "The observed backend did not confirm capture delivery"
        )


def capture(workload: Path, output: Path) -> None:
    """Ingest exactly one prepared prefix and retain its quiescent state.

    The workload cannot include a task, held answers or evaluation instructions.
    The application uses its ordinary model inventory and per-session batches.
    Keep the verified native inventory and Journal outside the application.
    """
    history, task = read_prepared(workload)
    if task is not None:
        raise ValueError("Expected an ingestion-only workload")
    output.mkdir(mode=0o700)
    base_url = model_url()
    provider = verify_models(base_url)
    port = int(os.environ["QDRANT_PORT"])
    with (
        TemporaryDirectory() as scratch,
        open_store(Path(scratch) / "source.sqlite", base_url, port) as (
            store,
            _,
        ),
        observed(store, output),
    ):
        for frame in ingestion_requests(history):
            request = parse_request(frame, str(frame["request_id"]))
            if not isinstance(request, IngestRequest):
                raise ValueError("Unexpected task in the ingestion workload")
            ingest(store, request)
        seal(store, workload, history, output, provider)


def seal(
    store: Memory,
    workload: Path,
    history: History,
    output: Path,
    provider: dict[str, object],
) -> None:
    """Seal the quiescent source before any new task can change it.

    Re-ingestion can produce different memories from identical text.
    Keep the original paired native snapshot alongside the observed writes.
    Only the disposable experiment owner performs this additional read.
    """
    base_url = model_url()
    port = int(os.environ["QDRANT_PORT"])
    binding = WorkloadBinding(
        sha256(workload.read_bytes()).hexdigest(),
        "original_history_prefix",
        history.history_id,
        tuple(session.session_id for session in history.sessions),
        "llama.cpp",
    )
    points = read_points(store, binding.scope, with_vectors=True)
    baseline = capture_pair(
        store, output / "native", binding, port, base_url=base_url
    )
    baseline.verified_manifest()
    save_private(
        output / "inventory.json",
        {
            "baseline_sha256": baseline.sha256,
            "workload_sha256": binding.history_sha256,
            "points_sha256": points_digest(points),
            "records": bodies(points),
            "models": provider,
        },
    )


def main() -> None:
    """Require fresh, private output under the caller's experiment directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    capture(args.workload, args.output)


if __name__ == "__main__":
    main()
