"""Observe successive native Mem0 adds in one disposable conversation."""

import json
from contextlib import nullcontext
from pathlib import Path

from memscope import Collector
from replay.memory.store import observe_add, open_store

from benchmarks.inputs.json_fields import items, record
from suite.observations.extraction import (
    ExtractionResponse,
    observe_extraction_responses,
)

CONVERSATION = "continued-conversation"
PREVIOUS_LOCATION = "ZEBRA-731"
NEW_LOCATION = "ORBIT-419"
INITIAL_BATCH = [
    {"role": "user", "content": f"Conversation turn {number:02d}. Thanks."}
    for number in range(1, 11)
] + [
    {
        "role": "user",
        "content": f"I keep my indigo notebook in locker {PREVIOUS_LOCATION}.",
    },
    {"role": "assistant", "content": "Understood. I noted the locker."},
]
FOLLOW_UP = [
    {
        "role": "user",
        "content": f"I moved my indigo notebook to {NEW_LOCATION}.",
    }
]


def _prompt(response: ExtractionResponse) -> str:
    assert response.request is not None
    request = record(json.loads(response.request))
    messages = [record(message) for message in items(request["messages"])]
    (content,) = [
        message["content"] for message in messages if message["role"] == "user"
    ]
    assert isinstance(content, str)
    return content


def _append(
    history: Path, ollama_url: str, qdrant_port: int, *, capture: bool
) -> tuple[list[ExtractionResponse], list[list[str]]]:
    batches: list[bytes] = []

    def deliver(batch: bytes) -> bool:
        batches.append(batch)
        return True

    results: list[list[str]] = []
    committed: dict[str, tuple[str, str]] = {}
    collector = Collector(deliver)
    try:
        with open_store(history, ollama_url, qdrant_port) as (
            store,
            collection,
        ):
            with observe_extraction_responses(
                store, include_request=True
            ) as responses:
                for messages in (INITIAL_BATCH, FOLLOW_UP):
                    observation = (
                        observe_add(
                            store,
                            collection,
                            collector,
                            committed,
                            CONVERSATION,
                        )
                        if capture
                        else nullcontext()
                    )
                    with observation:
                        added = store.add(
                            messages,
                            user_id="retention-control",
                            run_id=CONVERSATION,
                            infer=True,
                        )["results"]
                    results.append([row["memory"] for row in added])
                    if capture:
                        assert all(
                            committed[row["id"]][1] == row["memory"]
                            for row in added
                        )
    finally:
        drained = collector.close()

    assert drained
    events = [
        record(event)
        for batch in batches
        for event in items(record(json.loads(batch))["events"])
    ]
    if capture:
        assert all(event["session_id"] == CONVERSATION for event in events)
        operations = [
            event
            for event in events
            if record(event["payload"])["kind"] == "operation"
        ]
        assert len(operations) == 2
        assert operations[0]["operation_id"] != operations[1]["operation_id"]
        for operation, result in zip(operations, results, strict=True):
            assert record(operation["payload"])["status"] == "returned"
            assert [
                record(event["payload"])["text"]
                for event in events
                if record(event["payload"])["kind"] == "mutation"
                and event["operation_id"] == operation["operation_id"]
            ] == result
    else:
        assert not events
    return responses, results


def verify_continuation(
    scratch: Path, ollama_url: str, qdrant_port: int
) -> dict[str, object]:
    """Check follow-up extraction with and without write observation.

    Args:
        scratch: Private directory for the disposable SQLite histories.
        ollama_url: Verified local Ollama endpoint.
        qdrant_port: Loopback port of the suite's disposable Qdrant service.

    Returns:
        Evidence from the model requests, responses, and confirmed writes.
    """
    control, control_results = _append(
        scratch / "continuation-control.sqlite",
        ollama_url,
        qdrant_port,
        capture=False,
    )
    observed, observed_results = _append(
        scratch / "continuation.sqlite", ollama_url, qdrant_port, capture=True
    )
    assert len(control) == len(observed) == 2
    assert [reply.request for reply in observed] == [
        reply.request for reply in control
    ]
    assert all(reply.finish == "stop" for reply in observed + control)
    assert observed_results == control_results

    first = _prompt(observed[0])
    follow_up = _prompt(observed[1])
    before, _, new_messages = first.partition("## New Messages\n")
    window = follow_up.split("## Last k Messages\n", 1)[1].split("\n## ", 1)[0]
    existing_memories = follow_up.split("## Existing Memories\n", 1)[1].split(
        "\n## ", 1
    )[0]
    assert all(message["content"] in new_messages for message in INITIAL_BATCH)
    assert "Conversation turn" not in before
    assert sum(message["content"] in window for message in INITIAL_BATCH) == 10
    assert FOLLOW_UP[0]["content"] in follow_up
    assert any(NEW_LOCATION in text for text in observed_results[1])
    return {
        "extractions_per_arm": len(observed),
        "same_model_requests": True,
        "same_native_write_texts": True,
        "follow_up_recent_messages": window,
        "previous_location_in_recent_messages": PREVIOUS_LOCATION in window,
        "previous_location_in_existing_memories": PREVIOUS_LOCATION
        in existing_memories,
        "follow_up_response": observed[1].content,
        "confirmed_write_texts": observed_results,
    }
