"""Project a pinned original Mem0 trace into evidence and a held annotation."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import TypedDict
from uuid import uuid4

from benchmarks.inputs.json_fields import integer, items, record, text

_OPERATIONS = {
    "memory_system.extract_facts": "extraction",
    "memory_system.update_memory_decision": "update_decision",
    "memory_system.search_vector_store": "retrieval",
    "question-answering": "response",
}
_NODES = {
    "message": "message",
    "message & query": "query",
    "memory_entry": "memory",
    "memory_context": "context",
    "llm_response": "model_response",
    "prompt": "prompt",
    "similar_memories": "similar_memories",
}
_MAX_TRACE_BYTES = 32 * 1024 * 1024


class EvidenceNode(TypedDict):
    """One captured value from a permitted original operation."""

    kind: str
    text: str


class EvidenceOperation(TypedDict):
    """Original evidence edges in export order, with repeated links retained."""

    kind: str
    links: list[tuple[str, str]]


class TraceEvidence(TypedDict):
    """Portable offline evidence with opaque references and no scoring fields."""

    case_id: str
    nodes: dict[str, EvidenceNode]
    operations: dict[str, EvidenceOperation]


def _index(data: object, key: str) -> dict[str, dict[str, object]]:
    """Resolve source records by an unambiguous publisher identity."""
    records: dict[str, dict[str, object]] = {}
    for raw in items(data):
        row = record(raw)
        identity = text(row[key])
        if not identity or identity in records:
            raise ValueError("Missing or repeated original trace identity")
        records[identity] = row
    return records


def _project(
    data: dict[str, object],
) -> tuple[TraceEvidence, dict[str, object]]:
    """Retain operational evidence, with the reverse mapping held separately."""
    nodes = _index(data["nodes"], "full_node_id")
    operations = _index(data["operations"], "op_id")
    edges = _index(data["edges"], "edge_id")
    judge_operations = {
        ref
        for ref, entry in operations.items()
        if entry["op_name"] == "llm-judge"
    }
    judge_outputs = {
        text(edge["target_full_node_id"])
        for edge in edges.values()
        if edge["op_id"] in judge_operations
    }
    node_refs = {
        key: uuid4().hex
        for key, node in nodes.items()
        if node["category"] in _NODES and key not in judge_outputs
    }
    operation_refs = {
        key: uuid4().hex
        for key, operation in operations.items()
        if operation["op_name"] in _OPERATIONS
    }
    evidence: TraceEvidence = {
        "case_id": uuid4().hex,
        "nodes": {},
        "operations": {
            ref: {
                "kind": _OPERATIONS[text(operations[key]["op_name"])],
                "links": [],
            }
            for key, ref in operation_refs.items()
        },
    }
    for edge in edges.values():
        source, target, operation = (
            text(edge[field])
            for field in ("source_full_node_id", "target_full_node_id", "op_id")
        )
        if (
            source not in nodes
            or target not in nodes
            or operation not in operations
        ):
            raise ValueError("Original trace edge has an unknown endpoint")
        if (
            operation not in operation_refs
            or source not in node_refs
            or target not in node_refs
        ):
            continue
        for key in (source, target):
            ref = node_refs[key]
            if ref not in evidence["nodes"]:
                entry = nodes[key]
                evidence["nodes"][ref] = {
                    "kind": _NODES[text(entry["category"])],
                    "text": text(entry["value"]),
                }
        evidence["operations"][operation_refs[operation]]["links"].append(
            (node_refs[source], node_refs[target])
        )
    return evidence, {
        "case_id": evidence["case_id"],
        "original_nodes": {
            ref: key
            for key, ref in node_refs.items()
            if ref in evidence["nodes"]
        },
        "original_operations": {
            ref: key for key, ref in operation_refs.items()
        },
        "annotations": items(data["annotations"]),
        "source_edges": len(edges),
    }


def prepare_trace(
    source: Path, byte_count: int, sha256: str
) -> tuple[TraceEvidence, dict[str, object]]:
    """Verify and project one immutable Mem0 trace without exposing its labels.

    Args:
        source: Original publisher artifact in the trusted evaluation environment.
        byte_count: Exact artifact size from the pinned manifest.
        sha256: Complete publisher digest from the pinned manifest.

    Returns:
        Investigator evidence and evaluator-only annotations and source mapping.

    Raises:
        ValueError: The bytes, original reference structure, or source do not qualify.
    """
    if not 0 < byte_count <= _MAX_TRACE_BYTES or not re.fullmatch(
        r"[0-9a-f]{64}", sha256
    ):
        raise ValueError("Invalid original trace pin")
    with source.open("rb") as handle:
        raw = handle.read(byte_count + 1)
    if len(raw) != byte_count or hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError("Original trace differs from the pinned artifact")
    graph = record(json.loads(raw))
    metadata = record(graph["metadata"])
    if (
        metadata["memtracebench_system"] != "mem0"
        or metadata["memtracebench_dataset_source"] != "LongMemEval"
    ):
        raise ValueError("Unsupported MemTraceBench system or history source")
    evidence, held = _project(record(graph["data"]))
    held.update({"graph_id": text(graph["graph_id"]), "sha256": sha256})
    return evidence, held


def matched_recall_slots(evidence: TraceEvidence) -> tuple[int, int, int]:
    """Count retained retrieval, context, and matched slots without labels.

    A graph link can establish a retained handoff. These counts do not establish
    the recall policy, unobserved slots, ordering, or a fault cause.
    """
    retrieved: Counter[tuple[str, str]] = Counter()
    context: Counter[tuple[str, str]] = Counter()
    context_slots = 0
    nodes = evidence["nodes"]
    for operation in evidence["operations"].values():
        links = operation["links"]
        if operation["kind"] == "retrieval":
            retrieved.update(
                (source, target)
                for source, target in links
                if nodes[source]["kind"] == "query"
                and nodes[target]["kind"] == "memory"
            )
        if operation["kind"] == "response":
            response_inputs: dict[str, set[str]] = {}
            context_outputs: dict[str, set[str]] = {}
            for source, target in links:
                if nodes[target]["kind"] != "model_response":
                    continue
                if nodes[source]["kind"] == "query":
                    response_inputs.setdefault(target, set()).add(source)
                if nodes[source]["kind"] == "context":
                    context_outputs.setdefault(source, set()).add(target)
            for memory, captured in links:
                if (
                    nodes[memory]["kind"] != "memory"
                    or nodes[captured]["kind"] != "context"
                ):
                    continue
                context_slots += 1
                outputs = context_outputs.get(captured, set())
                if len(outputs) == 1:
                    queries = response_inputs.get(next(iter(outputs)), set())
                    if len(queries) == 1:
                        context[next(iter(queries)), memory] += 1
    return retrieved.total(), context_slots, (retrieved & context).total()


def main() -> None:
    """Prepare and exercise a pinned original graph with separate output paths."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("data_directory", type=Path)
    parser.add_argument("evidence_directory", type=Path)
    parser.add_argument("evaluation_directory", type=Path)
    parser.add_argument(
        "--file", help="Select one exact graph in the pinned manifest"
    )
    args = parser.parse_args()
    manifest = record(json.loads(args.manifest.read_text(encoding="utf-8")))
    files = record(manifest["files"])
    if args.file:
        files = {args.file: files[args.file]}
    if any(
        Path(name).name != name or Path(name).suffix != ".json"
        for name in files
    ):
        raise ValueError("Invalid source filename in the pinned manifest")
    visible, private = (
        args.evidence_directory.resolve(),
        args.evaluation_directory.resolve(),
    )
    if visible.is_relative_to(private) or private.is_relative_to(visible):
        raise ValueError(
            "Evidence and held labels need independent directories"
        )
    visible.mkdir(mode=0o700)
    private.mkdir(mode=0o700)
    source_edges = kept_edges = returned = context = matched = 0
    for name, pin in files.items():
        entry = record(pin)
        evidence, held = prepare_trace(
            args.data_directory / name,
            integer(entry["bytes"]),
            text(entry["sha256"]),
        )
        case = evidence["case_id"]
        held.update(
            {
                key: manifest[key]
                for key in ("dataset", "revision", "split", "source")
            }
            | {"file": name}
        )
        source_edges += integer(held["source_edges"])
        kept_edges += sum(
            len(operation["links"])
            for operation in evidence["operations"].values()
        )
        seen, injected, both = matched_recall_slots(evidence)
        returned += seen
        context += injected
        matched += both
        for output, payload in ((visible, evidence), (private, held)):
            with (output / f"{case}.json").open(
                "x", encoding="utf-8"
            ) as handle:
                json.dump(payload, handle, ensure_ascii=False)
    print(
        json.dumps(
            {
                "graphs": len(files),
                "original_edges": source_edges,
                "retained_edges": kept_edges,
                "recall_slots": returned,
                "context_slots": context,
                "matched_slots": matched,
            }
        )
    )


if __name__ == "__main__":
    main()
