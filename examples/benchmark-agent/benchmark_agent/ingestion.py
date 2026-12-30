"""Submit original application input to the normal Mem0 add path."""

from datetime import date

from benchmark_agent.memory.observation_time import historical_observation
from benchmark_agent.memory.store import Memory
from benchmark_agent.protocol import IngestRequest


def ingest(
    store: Memory,
    request: IngestRequest,
    *,
    historical_dates: bool = True,
    recorded_native_day: date | None = None,
    source_name: str | None = None,
) -> int:
    """Apply one original batch without regenerating its messages.

    Args:
        store: The application's existing native memory instance.
        request: Original role, time and content supplied to the app.
        historical_dates: Apply the pinned historical extraction date adapter.
        recorded_native_day: Observed native date for an isolated replay.
        source_name: Optional task reference for a single original user message.

    Returns:
        The count reported by the actual native add response.
    """
    metadata: dict[str, object] = {"history_id": request.history_id}
    if request.reference_date is not None:
        metadata["reference_date"] = request.reference_date.isoformat()
    turns = []
    for message in request.messages:
        turn = {"role": message.role, "content": message.content}
        if (
            source_name is not None
            and len(request.messages) == 1
            and message.role == "user"
        ):
            turn["name"] = source_name
        if message.original_time is not None:
            turn["original_time"] = message.original_time
        if message.speaker is not None:
            turn["speaker"] = message.speaker
        turns.append(turn)
    reference = (
        (request.reference_date or recorded_native_day)
        if historical_dates
        else None
    )
    with historical_observation(store.llm, reference):
        result = store.add(
            turns,
            user_id=request.history_id,
            run_id=request.session_id,
            metadata=metadata,
            infer=True,
        )
    return len(result["results"])
