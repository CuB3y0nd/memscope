"""Replay a prepared history through the Reference Target memory adapter."""

from memscope import Collector

from benchmarks.inputs.schema import History, Message, source_datetime
from replay.memory.observation_time import historical_observation
from replay.memory.store import Memory, observe_add


def ingest(
    store: Memory,
    collection: str,
    history: History,
    collector: Collector,
) -> tuple[dict[str, tuple[str, str]], int]:
    """Submit each allowed source session using one native inferred add.

    Args:
        store: Dedicated Mem0 instance for this execution.
        collection: Native vector collection scoped to the execution.
        history: Prepared history prefix in source session order.
        collector: Backend Adapter's evidence queue.

    Returns:
        A map from native IDs to the captured write event and exact text, and
        the count of results reported by native add calls.
    """
    writes: dict[str, tuple[str, str]] = {}
    added = 0
    for session in history.sessions:
        day = (
            source_datetime(session.original_time).date()
            if session.original_time
            else None
        )
        if day is None:
            print(
                "Session date unavailable. Native extraction uses the processing date."
            )
        with (
            historical_observation(store.llm, day),
            observe_add(
                store,
                collection,
                collector,
                writes,
                session.session_id,
            ),
        ):
            result = store.add(
                [_native_message(message) for message in session.messages],
                user_id=history.history_id,
                run_id=session.session_id,
                metadata={"history_id": history.history_id},
                infer=True,
            )
        added += len(result["results"])
    return writes, added


def _native_message(message: Message) -> dict[str, str]:
    """Preserve a supported original role and its exact text for Mem0."""
    if message.original_role in ("user", "assistant"):
        return {"role": message.original_role, "content": message.content}
    raise ValueError("Unsupported textual turn for the Mem0 adapter")
