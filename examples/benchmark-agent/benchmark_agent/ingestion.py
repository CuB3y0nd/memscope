"""Submit original application input to the normal Mem0 add path."""

from benchmark_agent.memory.observation_time import historical_observation
from benchmark_agent.memory.store import Memory
from benchmark_agent.protocol import IngestRequest


def ingest(
    store: Memory, request: IngestRequest, *, historical_dates: bool = True
) -> int:
    """Apply one original batch without regenerating its messages.

    Args:
        store: The application's existing native memory instance.
        request: Original role, time and content supplied to the app.
        historical_dates: Apply the pinned historical extraction date adapter.

    Returns:
        The count reported by the actual native add response.
    """
    metadata: dict[str, object] = {"history_id": request.history_id}
    if request.reference_date is not None:
        metadata["reference_date"] = request.reference_date.isoformat()
    turns = []
    for message in request.messages:
        turn = {"role": message.role, "content": message.content}
        if message.original_time is not None:
            turn["original_time"] = message.original_time
        if message.speaker is not None:
            turn["speaker"] = message.speaker
        turns.append(turn)
    date = request.reference_date if historical_dates else None
    with historical_observation(store.llm, date):
        result = store.add(
            turns,
            user_id=request.history_id,
            run_id=request.session_id,
            metadata=metadata,
            infer=True,
        )
    return len(result["results"])
