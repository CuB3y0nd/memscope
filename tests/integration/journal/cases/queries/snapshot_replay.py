"""Check a real benchmark inventory on a separately restored Mem0 copy."""

import argparse
import asyncio
import json
import os
import shutil
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from backends.mem0.suite.snapshots.paired import (
    PairedSnapshot,
    WorkloadBinding,
    capture_pair,
    restore_pair,
)
from backends.mem0.suite.snapshots.replacement import (
    bodies,
    read_points,
)
from benchmark_agent.application import BenchmarkAgent
from benchmark_agent.ingestion import ingest
from benchmark_agent.memory.store import open_store
from benchmark_agent.model.client import answer_client
from benchmark_agent.model.inventory import verify_models
from benchmark_agent.profile import model_url
from benchmark_agent.protocol import IngestRequest, parse_request
from fixtures.selected_checks import check, check_json
from fixtures.snapshots import import_snapshot
from journal_evidence import journal_reader, save_journal
from memscope import MemScope
from openai import APITimeoutError
from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
)
from transport.sdk import sdk_environment

from benchmarks.application import requests
from benchmarks.evaluators.journal import save_private
from benchmarks.evaluators.review import persist_review
from benchmarks.inputs.json_fields import items, record
from benchmarks.inputs.prepared import read_workload
from cases.queries.checks import identity, run_body
from cases.queries.comparison import Comparison
from cases.queries.snapshot_checks import approve


def task_entry(run: WireObject) -> WireObject:
    """Resolve the exact start from the observed run regardless of its page position."""
    event_id = run["start"]["event_id"]
    entry: WireObject = request(
        f"events/{EXECUTION_SOURCE}/{event_id}", token=READ_TOKEN
    )
    assert entry["observation"]["run_id"] == run["run_id"]
    assert entry["observation"]["payload"]["kind"] == "task_started"
    return entry


def main() -> None:
    """Freeze the full native state and verify the exact submitted approval operands."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--journal", type=Path, help="Retain the actual replay's Journal."
    )
    parser.add_argument(
        "--review",
        type=Path,
        help="Keep the Journal open for a review on stdin and save its receipt.",
    )
    parser.add_argument(
        "--comparison", type=Path, help="Use an approved local comparison plan."
    )
    parser.add_argument("--arm", choices=("control", "treatment"))
    parser.add_argument(
        "--retain-snapshot",
        type=Path,
        help="Retain the exact native task-entry artifact.",
    )
    args = parser.parse_args()
    if bool(args.comparison) != bool(args.arm) or (
        args.arm and not args.journal
    ):
        parser.error("A comparison requires --comparison, --arm and --journal")
    comparison_evidence: dict[str, object] | None = None
    workload_path, reference_path, report = (
        args.workload,
        args.reference,
        args.report,
    )
    outputs = [
        path
        for path in (report, args.journal, args.review, args.retain_snapshot)
        if path is not None
    ]
    if len(set(outputs)) != len(outputs) or any(
        not path.is_absolute() or path.exists() or not path.parent.is_dir()
        for path in outputs
    ):
        parser.error(
            "Outputs must be distinct, new absolute paths in existing directories"
        )
    reference_bytes = reference_path.read_bytes()
    reference = json.loads(reference_bytes)
    assert (
        isinstance(reference, list)
        and reference
        and all(isinstance(text, str) for text in reference)
    )
    port = int(os.environ["QDRANT_PORT"])
    base_url = model_url()
    history, _ = read_workload(workload_path)
    frames = list(requests(workload_path))
    inputs = [
        parse_request(frame, str(frame["request_id"])) for frame in frames
    ]
    binding = WorkloadBinding(
        sha256(workload_path.read_bytes()).hexdigest(),
        "original_history_prefix",
        history.history_id,
        tuple(session.session_id for session in history.sessions),
        "llama.cpp",
    )
    with TemporaryDirectory() as scratch:
        directory = Path(scratch)
        bundle = directory / "baseline"
        approval = approve(private=True)
        independent_input = check_json(
            "freeze-reference",
            {
                "check": approval,
                "texts": reference,
                "source": {
                    "kind": "Attestation",
                    "note": "Private reference frozen before the workload.",
                },
            },
        )
        comparison = (
            Comparison.read(
                args.comparison,
                binding.history_sha256,
                sha256(reference_bytes).hexdigest(),
            )
            if args.comparison is not None
            else None
        )
        provider = verify_models(base_url)
        ingested = {}
        with sdk_environment():
            if comparison is None:
                ingestion = MemScope()
                assert ingestion.wait_until_ready(3), ingestion.issues
                try:
                    with (
                        open_store(
                            directory / "source.sqlite", base_url, port
                        ) as (
                            source,
                            _,
                        ),
                    ):
                        assert ingestion.instrument(source) is source
                        assert ingestion.source_of(source) == SOURCE_ID
                        for frame in inputs[:-1]:
                            assert isinstance(frame, IngestRequest)
                            ingest(source, frame)
                        artifact = capture_pair(
                            source, bundle, binding, port, base_url=base_url
                        )
                finally:
                    ingested = ingestion.finish()
            else:
                artifact = comparison.baseline
                if artifact.verified_manifest().get("entity_index") is not None:
                    raise ValueError(
                        "This comparison requires a primary-only index"
                    )

            # A configured backend source binds to one live instance per SDK.
            # Reopen the model client with the restored instance's capture scope.
            execution = MemScope()
            assert execution.wait_until_ready(3), execution.issues
            try:
                with (
                    restore_pair(
                        artifact,
                        binding,
                        scratch=directory,
                        base_url=base_url,
                        qdrant_port=port,
                    ) as restored,
                    asyncio.Runner() as runtime,
                ):
                    model = answer_client(base_url)
                    target = BenchmarkAgent(
                        restored,
                        model,
                        execution,
                        directory / "sessions.sqlite",
                        historical_dates=True,
                    )
                    assert execution.source_of(restored) == SOURCE_ID
                    assert execution.source_of(model) == EXECUTION_SOURCE
                    collection = restored.vector_store.collection_name
                    before = read_points(
                        restored,
                        history.history_id,
                        with_vectors=comparison is not None,
                    )
                    after = before
                    if comparison is not None:
                        after, comparison_evidence = comparison.prepare_arm(
                            args.arm,
                            restored,
                            binding,
                            before,
                            bundle,
                            port,
                            base_url,
                        )
                    records = bodies(after)
                    captured_at = datetime.now(UTC).isoformat()
                    assert records
                    try:
                        runtime.run(target.handle(inputs[-1]))
                    except APITimeoutError:
                        # A downstream answer can time out after the application
                        # records task entry. Verify the terminal event separately.
                        pass
                    finally:
                        runtime.run(model.close())
                    assert (
                        read_points(
                            restored,
                            history.history_id,
                            with_vectors=comparison is not None,
                        )
                        == after
                    )
                    trace = target.trace
                    assert trace is not None
            finally:
                completed = execution.finish()
        assert all(
            source and source.delivery == "drained"
            for source in (*ingested.values(), *completed.values())
        )
        if comparison is not None and any(
            source is None
            or source.known_lost
            or source.unconfirmed
            or source.unsettled
            for source in completed.values()
        ):
            raise ValueError(
                "The comparison has unsettled or missing captured evidence"
            )
        run: WireObject = request(
            f"runs/{EXECUTION_SOURCE}/{trace['run_id']}", token=READ_TOKEN
        )
        entry = task_entry(run)
        assert run["result"]["outcome"] in ("completed", "failed")
        assert run["recalls"]["searches"] and run["contexts"]
        members = [
            {"event_id": identity(), "native_id": key, "text": text}
            for key, text in records.items()
        ]
        task_entry_digest = sha256(
            (bundle / "manifest.json").read_bytes()
        ).hexdigest()
        if args.retain_snapshot is not None:
            retained = shutil.copytree(bundle, args.retain_snapshot)
            PairedSnapshot(retained, task_entry_digest).verified_manifest()
        receipt = import_snapshot(
            bundle,
            {
                "schema_version": 1,
                "source_id": SOURCE_ID,
                "event_id": identity(),
                "readback": {"kind": "inventory", "records": members},
                "snapshot": {
                    "native_scope": collection,
                    "scope_lifecycle": identity(),
                    "captured_at": captured_at,
                    "through": entry["position"],
                    "through_event": {
                        "source_id": EXECUTION_SOURCE,
                        "event_id": entry["observation"]["event_id"],
                    },
                    "artifacts": [
                        {
                            "name": file.name,
                            "byte_length": str(file.stat().st_size),
                            "sha256": sha256(file.read_bytes()).hexdigest(),
                        }
                        for file in sorted(bundle.iterdir())
                    ],
                },
            },
        )
        registration = check_json(
            "run",
            run_body(
                approval,
                {"source_id": SOURCE_ID, "event_id": receipt["event_id"]},
                reference={"kind": "Reuse", "data": independent_input},
                confirm_applicability=True,
            ),
        )
        pending = check("pending", "--job-id", registration["job_id"])
        (predicate,) = pending["requests"]
        assert predicate["kind"] == "satisfies"
        assert pending["data"] == independent_input
        assert (
            predicate["actual"] == list(records.values())
            and predicate["evidence"] == reference
        )
        if args.journal is not None:
            journal_port = urlsplit(BASE_URL).port
            assert journal_port is not None
            exported = save_journal(
                journal_reader(journal_port, READ_TOKEN),
                SOURCE_ID,
                EXECUTION_SOURCE,
                run["run_id"],
                args.journal,
            )
            assert exported is not None
            assert (
                exported["run_id"],
                exported["start"],
                exported["result"],
            ) == (
                run["run_id"],
                run["start"],
                run["result"],
            )
        if comparison_evidence is not None:
            assert comparison is not None and args.journal is not None
            artifact.verified_manifest()
            events = items(
                record(json.loads(args.journal.read_text(encoding="utf-8")))[
                    "events"
                ]
            )
            mutation = comparison.mutation_reference(
                events, args.arm, SOURCE_ID
            )
            if mutation is not None:
                comparison_evidence["write_event_id"] = mutation
            comparison_evidence["provider"] = provider
        save_private(
            report,
            {
                "records": len(records),
                "members": members,
                "subject": pending["subject"],
                "through": entry["position"],
                "predicate": predicate,
                "registration": registration,
                "pending": pending,
                "baseline_sha256": artifact.sha256,
                "task_entry_artifact_sha256": task_entry_digest,
                "workload_sha256": binding.history_sha256,
                "reference_sha256": sha256(reference_bytes).hexdigest(),
                "status": "pending_independent_review",
                "task_outcome": run["result"]["outcome"],
                **(
                    {"comparison": comparison_evidence}
                    if comparison_evidence is not None
                    else {}
                ),
            },
        )
        print(
            f"Real restored Mem0 check matched all {len(records)} native records to the approved task-entry snapshot.",
            flush=True,
        )
        if args.review is not None:
            print(
                "Read the private predicate and submit one independent review as JSON.",
                flush=True,
            )
            persist_review(
                Path(os.environ["MEMSCOPE_CLI"]),
                registration,
                pending,
                args.review,
                sys.stdin.buffer,
            )
            reviewed = record(
                json.loads(args.review.read_text(encoding="utf-8"))
            )
            check_id = record(reviewed["result"])["check_id"]
            request(f"checks/{check_id}", 404, token=READ_TOKEN)
            print(
                "The reviewed result was stored and read back from the Journal.",
                flush=True,
            )


if __name__ == "__main__":
    main()
