"""Native scoped reads used by the disposable test controls."""

from benchmark_agent.memory.store import Memory

from benchmarks.inputs.json_fields import items, record


def search_hits(
    store: Memory, history_id: str, query: str
) -> list[dict[str, object]]:
    """Return the native ordered result items for a selected test scope."""
    result = store.search(
        query,
        filters={"user_id": history_id, "history_id": history_id},
        top_k=3,
    )
    return [record(hit) for hit in items(record(result)["results"])]
