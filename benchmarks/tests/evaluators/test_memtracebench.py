"""Check label separation and original trace reference integrity."""

import hashlib
import json
from pathlib import Path

import pytest

from benchmarks.evaluators.memtracebench import (
    matched_recall_slots,
    prepare_trace,
)


def _artifact(
    path: Path, *, missing: bool = False, different_query: bool = False
) -> tuple[int, str]:
    """Build a graph with misleadingly similar answer and judge node shapes."""
    nodes = {
        "original-query": ("message & query", "What changed?"),
        "original-memory": ("memory_entry", "The record was revised."),
        "original-context": ("memory_context", "The record was revised."),
        "original-reply": ("llm_response", "It was revised."),
        "original-golden": ("golden_answers", "held-golden"),
        "original-judge": ("llm_response", "held-judge"),
        "original-score": ("variable", "held-score"),
    }
    operations = {
        "original-retrieval": "memory_system.search_vector_store",
        "original-answering": "question-answering",
        "original-grading": "llm-judge",
    }
    links = [
        ("original-retrieval", "original-query", "original-memory"),
        ("original-retrieval", "original-query", "original-memory"),
        ("original-answering", "original-memory", "original-context"),
        ("original-answering", "original-query", "original-reply"),
        ("original-answering", "original-context", "original-reply"),
        ("original-grading", "original-golden", "original-judge"),
        ("original-grading", "original-judge", "original-score"),
    ]
    if missing:
        links.append(("original-answering", "unresolved", "original-reply"))
    if different_query:
        nodes["other-query"] = ("message & query", "A separate question")
        links.remove(("original-answering", "original-query", "original-reply"))
        links.append(("original-answering", "other-query", "original-reply"))
    raw = json.dumps(
        {
            "graph_id": "publisher-graph",
            "metadata": {
                "memtracebench_system": "mem0",
                "memtracebench_dataset_source": "LongMemEval",
                "extra": "held-metadata",
            },
            "data": {
                "nodes": [
                    {"full_node_id": key, "category": kind, "value": value}
                    for key, (kind, value) in nodes.items()
                ],
                "operations": [
                    {"op_id": key, "op_name": name}
                    for key, name in operations.items()
                ],
                "edges": [
                    {
                        "edge_id": str(index),
                        "op_id": operation,
                        "source_full_node_id": source,
                        "target_full_node_id": target,
                    }
                    for index, (operation, source, target) in enumerate(links)
                ],
                "annotations": [
                    {
                        "final_op_id": "original-answering",
                        "reason": "held-annotation",
                    }
                ],
            },
        }
    ).encode()
    path.write_bytes(raw)
    return len(raw), hashlib.sha256(raw).hexdigest()


def test_keeps_repeated_operational_links_and_holds_evaluation_fields(
    tmp_path: Path,
) -> None:
    """Show only permitted evidence while retaining an evaluator-side ID map."""
    path = tmp_path / "source.json"
    evidence, held = prepare_trace(path, *_artifact(path))
    assert matched_recall_slots(evidence) == (2, 1, 1)
    assert {node["text"] for node in evidence["nodes"].values()} == {
        "What changed?",
        "The record was revised.",
        "It was revised.",
    }
    visible = json.dumps(evidence)
    assert all(
        key not in visible for key in ("held-", "original-", "publisher-")
    )
    assert held["case_id"] == evidence["case_id"]
    original_ops = held["original_operations"]
    assert isinstance(original_ops, dict)
    assert set(original_ops) == set(evidence["operations"])
    assert set(original_ops.values()) == {
        "original-answering",
        "original-retrieval",
    }
    assert held["annotations"] == [
        {"final_op_id": "original-answering", "reason": "held-annotation"}
    ]


def test_rejects_unmapped_original_edge(tmp_path: Path) -> None:
    """An input with unresolved source edges cannot supply a qualified projection."""
    path = tmp_path / "source.json"
    with pytest.raises(ValueError, match="unknown endpoint"):
        prepare_trace(path, *_artifact(path, missing=True))


def test_refuses_to_join_memory_from_a_different_query(tmp_path: Path) -> None:
    """A reused Memory ID alone cannot establish the recall-to-context handoff."""
    path = tmp_path / "source.json"
    evidence, _ = prepare_trace(path, *_artifact(path, different_query=True))
    assert matched_recall_slots(evidence) == (2, 1, 0)


def test_checks_pin_before_exporting_evidence(tmp_path: Path) -> None:
    """A modified artifact cannot silently replace a frozen original trace."""
    path = tmp_path / "source.json"
    count, digest = _artifact(path)
    path.write_bytes(
        path.read_bytes().replace(b"publisher-graph", b"modified--graph")
    )
    with pytest.raises(ValueError, match="pinned artifact"):
        prepare_trace(path, count, digest)
