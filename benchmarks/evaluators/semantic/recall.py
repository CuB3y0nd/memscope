"""Compare one approved public benchmark claim with independently observed recall."""

import argparse
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from benchmarks.evaluators.coverage import has_capture_gap
from benchmarks.evaluators.semantic.input import load_claim
from benchmarks.evaluators.semantic.mspec import (
    RetrievalSubject,
    candidate_result,
    prepare_check,
)
from benchmarks.evaluators.semantic.ollama import METHOD_VERSION, OllamaReview
from benchmarks.evaluators.semantic.review import (
    EvidenceSlot,
    Projection,
)
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.preparation.manifest import load_manifest


@dataclass(frozen=True)
class ReplayEvidence:
    """One checked recall and surrounding observed evidence at its Journal cut."""

    retrieval: RetrievalSubject | None
    writes: Projection
    recall: Projection
    model_memory: Projection


def _position(value: object) -> int:
    """Validate a decimal Journal position without floating-point conversion."""
    raw = text(value)
    position = int(raw)
    if not 0 <= position < 2**63 or str(position) != raw:
        raise ValueError("Invalid Journal position")
    return position


def _read(path: Path) -> dict[str, object]:
    """Read one private JSON object supplied by the evaluator operator."""
    return record(json.loads(path.read_text(encoding="utf-8")))


def _bound_events(
    trace: dict[str, object], journal: dict[str, object]
) -> tuple[dict[str, object], tuple[dict[str, object], ...]]:
    """Check the actual run, source registration and fixed collection boundary."""
    run = record(journal["run"])
    if (run["run_id"], run["source_id"], run["session_id"]) != (
        trace["run_id"],
        trace["execution_source_id"],
        trace["session_id"],
    ) or record(run["coverage"])["through"] != journal["through"]:
        raise ValueError(
            "Replay and Journal do not identify the same run and position"
        )
    through = _position(journal["through"])
    rows = tuple(map(record, items(journal["events"])))
    positions = [_position(row["position"]) for row in rows]
    if len(set(positions)) != len(positions) or any(
        p > through for p in positions
    ):
        raise ValueError(
            "Journal evidence is duplicated or beyond the selected position"
        )
    return run, rows


def _backend_evidence(
    trace: dict[str, object],
    journal: dict[str, object],
    run: dict[str, object],
    rows: tuple[dict[str, object], ...],
) -> tuple[RetrievalSubject | None, Projection, Projection]:
    """Project prior observed writes and exactly one captured native search."""
    backend = text(trace["backend_source_id"])
    searches = record(run["recalls"])
    projected = tuple(map(record, items(searches["searches"])))
    recall_rows = []
    for row in rows:
        event = record(row["observation"])
        if (
            row["source_id"] == backend
            and event.get("run_id") == run["run_id"]
            and event.get("session_id") == run["session_id"]
            and record(event["payload"])["kind"] == "retrieval"
        ):
            recall_rows.append((row, event))
    if len(recall_rows) != 1 or len(projected) != 1 or searches["truncated"]:
        return (
            None,
            Projection("writes", (), False),
            Projection("recall", (), False),
        )
    raw, event = recall_rows[0]
    summary = projected[0]
    if (
        summary["source_id"] != backend
        or summary["event_id"] != event["event_id"]
        or summary["event_id"] != trace["retrieval_event_id"]
        or not event.get("operation_id")
    ):
        raise ValueError("Native search and Journal projection disagree")
    raw_hits = tuple(map(record, items(record(event["payload"])["hits"])))
    view_hits = tuple(map(record, items(summary["hits"])))
    raw_slots = [(hit["native_id"], hit["text"]) for hit in raw_hits]
    if raw_slots != [(hit["native_id"], hit["text"]) for hit in view_hits]:
        raise ValueError(
            "Native search slots differ from the Journal projection"
        )
    recall_slots = tuple(
        EvidenceSlot(backend, text(event["event_id"]), index, text(hit["text"]))
        for index, hit in enumerate(raw_hits)
    )
    profile = record(trace["backend_profile"])
    # This adapter records the whole returned list or a gap. Open-source
    # coverage is not interpreted as a complete backend or task history.
    complete = (
        profile["adapter"] == "mem0"
        and "recall" in items(profile["observations"])
        and trace["journal_delivery_confirmed"] is True
        and not has_capture_gap(
            journal, backend, text(run["session_id"]), run=text(run["run_id"])
        )
    )

    recall_at = _position(raw["position"])
    sessions = record(record(trace["workload"])["sessions"])
    writes = []
    for row in sorted(rows, key=lambda row: _position(row["position"])):
        if (
            row["source_id"] != backend
            or _position(row["position"]) >= recall_at
        ):
            continue
        observation = record(row["observation"])
        if observation.get("session_id") not in sessions:
            continue
        payload = record(observation["payload"])
        if (
            payload["kind"] == "mutation"
            and payload["change"] == "write"
            and isinstance(body := payload.get("text"), str)
            and row.get("observed_version_id")
        ):
            writes.append(
                EvidenceSlot(backend, text(observation["event_id"]), 0, body)
            )
    # Prior observed writes are useful witnesses, but do not establish a
    # complete before-state or current native liveness.
    return (
        RetrievalSubject(backend, event, complete),
        Projection("writes", tuple(writes), False),
        Projection("recall", recall_slots, complete),
    )


def _model_memory(
    trace: dict[str, object],
    journal: dict[str, object],
    run: dict[str, object],
    rows: tuple[dict[str, object], ...],
) -> Projection:
    """Verify the recorded context and expose its actual memory fragments."""
    projected = tuple(map(record, items(run["contexts"])))
    if len(projected) != 1 or run["contexts_truncated"]:
        return Projection("model_memory", (), False)
    context = projected[0]
    observed = []
    for row in rows:
        event = record(row["observation"])
        payload = record(event["payload"])
        if (
            row["source_id"] == run["source_id"]
            and event.get("run_id") == run["run_id"]
            and event.get("session_id") == run["session_id"]
            and payload["kind"] == "context_use"
        ):
            observed.append((event["event_id"], payload))
    if len(observed) != 1:
        return Projection("model_memory", (), False)
    event_id, actual = observed[0]
    if (event_id, actual["invocation_id"]) != (
        context["event_id"],
        context["invocation_id"],
    ):
        raise ValueError("Model invocation and Journal projection disagree")
    if actual["mapping_coverage"] != context["mapping_coverage"]:
        raise ValueError("Model memory mapping differs from the observed event")
    visible = [
        record(fragment)["injected"] for fragment in items(context["memories"])
    ]
    if visible != [
        record(fragment)["injected"] for fragment in items(actual["memories"])
    ]:
        raise ValueError(
            "Observed context fragments differ from the Journal projection"
        )
    slots = []
    for index, fragment in enumerate(map(record, visible)):
        if fragment["status"] == "available":
            slots.append(
                EvidenceSlot(
                    text(run["source_id"]),
                    text(context["event_id"]),
                    index,
                    text(fragment["text"]),
                )
            )
    recorded_requests = tuple(
        map(record, items(trace.get("model_requests", [])))
    )
    complete = (
        context["mapping_coverage"] == "complete"
        and len(slots) == len(visible)
        and len(recorded_requests) == 1
        and recorded_requests[0].get("context_event_id") == context["event_id"]
        and trace["journal_delivery_confirmed"] is True
        and not has_capture_gap(
            journal,
            text(run["source_id"]),
            text(run["session_id"]),
            run=text(run["run_id"]),
        )
    )
    return Projection("model_memory", tuple(slots), complete)


def project_recall(
    trace: dict[str, object], journal: dict[str, object]
) -> ReplayEvidence:
    """Resolve the actual Retrieval subject and its surrounding evidence."""
    run, rows = _bound_events(trace, journal)
    subject, writes, recall = _backend_evidence(trace, journal, run, rows)
    return ReplayEvidence(
        subject, writes, recall, _model_memory(trace, journal, run, rows)
    )


def main() -> None:
    """Evaluate one held, approved HaluMem answer-evidence claim locally."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("journal", type=Path)
    parser.add_argument(
        "--spec",
        type=Path,
        default=Path("benchmarks/rules/recall-sufficiency.mspec"),
    )
    parser.add_argument("--rule", default="recall_sufficiency")
    parser.add_argument(
        "--memscope", type=Path, default=Path("target/debug/memscope")
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument(
        "--claim",
        type=int,
        required=True,
        help="Approved zero-based answer-evidence position.",
    )
    parser.add_argument(
        "--model", required=True, help="Installed local Ollama model tag."
    )
    parser.add_argument(
        "--digest",
        required=True,
        help="Exact digest reported by the local Ollama model list.",
    )
    parser.add_argument("--port", type=int, default=11434)
    args = parser.parse_args()
    try:
        trace, journal = (_read(path) for path in (args.trace, args.journal))
        manifest = load_manifest(args.manifest)
        workload = record(trace["workload"])
        if trace["task_id"] != workload["task_id"]:
            raise ValueError(
                "Trusted provenance does not identify the replayed task"
            )
        claim = load_claim(manifest, args.dataset, workload, args.claim)
        profile = record(record(trace["runtime"])["profile"])
        target_models = (
            record(profile["answer"]),
            record(profile["extraction"]),
        )
        if any(
            args.model == model["tag"] or args.digest == model["digest"]
            for model in target_models
        ):
            raise ValueError("Select an independent local evaluator model")
        if not 1 <= args.port <= 65535:
            raise ValueError("Invalid local evaluator port")
        observed = project_recall(trace, journal)
        check = prepare_check(
            args.memscope,
            args.spec,
            args.rule,
            observed.retrieval,
            claim.text,
            tuple(slot.text for slot in observed.recall.slots),
        )
        candidate = None
        if (request := check.request) is not None:
            provider = OllamaReview(args.model, args.digest, args.port)
            provider.verify_model()
            response = provider.decide(
                request.criterion, request.actual, request.evidence
            )
            provider.verify_model()
            candidate = candidate_result(
                request,
                response,
                tuple(slot.reference() for slot in observed.recall.slots),
            )
        print(
            json.dumps(
                {
                    "method": "ollama_entailment",
                    "method_version": METHOD_VERSION,
                    "model": args.model,
                    "model_digest": args.digest,
                    "source_task": claim.source_task,
                    "independent_input": {
                        "dataset_sha256": manifest.dataset.digest,
                        "dataset_revision": manifest.dataset.revision,
                        "split": manifest.split,
                        "path": claim.source_pointer,
                    },
                    "through": journal["through"],
                    "check": check.result,
                    "candidate": candidate,
                    "observed_evidence": {
                        projection.kind: {
                            "complete": projection.complete,
                            "slots": [
                                slot.reference() for slot in projection.slots
                            ],
                        }
                        for projection in (
                            observed.writes,
                            observed.recall,
                            observed.model_memory,
                        )
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    except (KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Private semantic review failed: {error}\n")


if __name__ == "__main__":
    main()
