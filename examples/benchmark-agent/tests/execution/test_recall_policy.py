"""Verify ranked selection and stable recall positions under a memory budget."""

import pytest
from benchmark_agent.memory.context import RecallPolicy, pack
from benchmark_agent.model.prompt import MEMORY_PREFIX


def test_ranked_fragments_keep_their_original_positions() -> None:
    """A missing slot never renumbers later evidence."""
    hits = {
        "results": [
            {"id": "a", "memory": "海岸"},
            {"id": "missing"},
            {"id": "c", "memory": "blue"},
        ]
    }
    content, entries = pack(hits, RecallPolicy.parse({"top_k": 3, "limit": 8}))
    assert content == MEMORY_PREFIX + "海岸\n\nblue"
    assert [entry.position for entry in entries] == [0, 2]
    assert [
        content[start:end] for start, end in (entry.span for entry in entries)
    ] == ["海岸", "blue"]
    content, entries = pack(hits, RecallPolicy(), include=[2])
    assert content == MEMORY_PREFIX + "blue"
    assert [entry.position for entry in entries] == [2]


def test_budget_counts_utf8_and_never_skips_a_larger_valid_record() -> None:
    """Preserve rank and leave out a memory before it would exceed the budget."""
    hits = {
        "results": [
            {"id": "a", "memory": "海岸"},
            {"id": "b", "memory": "very long"},
            {"id": "c", "memory": "x"},
        ]
    }
    policy = RecallPolicy(bytes=len(MEMORY_PREFIX.encode()) + 6 + 3)
    content, entries = pack(hits, policy)
    assert content == MEMORY_PREFIX + "海岸"
    assert [entry.position for entry in entries] == [0]
    assert pack(hits, RecallPolicy(limit=0)) == ("", [])
    assert pack(hits, RecallPolicy(limit=1))[1] == entries
    assert pack(hits, RecallPolicy(bytes=0)) == ("", [])


@pytest.mark.parametrize(
    "raw",
    [
        {"top_k": 21},
        {"top_k": True},
        {"limit": 9},
        {"bytes": -1},
        {"rerank": "always"},
    ],
)
def test_unobservable_recall_profiles_are_rejected(
    raw: dict[str, object],
) -> None:
    """Validate bounds before admitting any search."""
    with pytest.raises(ValueError, match="Recall|recall"):
        RecallPolicy.parse(raw)
