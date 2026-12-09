"""Verify a recorded context's exact provenance through both read transports."""

import json
import uuid

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    captured_version,
    request,
    submit,
)

from cases.queries.mcp import rpc


def trace_request(source: str, event: str) -> WireObject:
    """Address the same model context as the HTTP resource."""
    return {
        "name": "trace_memory_sources",
        "arguments": {"source_id": source, "event_id": event},
    }


def record_use(
    *hits: WireObject,
    position: int = 0,
    recall_session: str = "trace-task-session",
    recall_run: str | None = None,
    fragment: str | None = None,
) -> tuple[WireObject, WireObject]:
    """Submit a search and a model context declaring one exact result slot."""
    run_id = str(uuid.uuid4())
    recall = {
        "event_id": str(uuid.uuid4()),
        "session_id": recall_session,
        "payload": {
            "kind": "retrieval",
            "run_id": run_id if recall_run is None else recall_run,
            "query": "Where is the notebook?",
            "hits": list(hits),
        },
    }
    context = {
        "event_id": str(uuid.uuid4()),
        "session_id": "trace-task-session",
        "payload": {
            "kind": "context_use",
            "run_id": run_id,
            "fragment": hits[0]["text"] if fragment is None else fragment,
            "retrieval": {
                "source_id": SOURCE_ID,
                "event_id": recall["event_id"],
                "position": position,
                "native_id": hits[0]["native_id"],
            },
        },
    }
    submit([recall])
    submit([context], EXECUTION_TOKEN)
    return context, recall


def read_trace(context: WireObject) -> WireObject:
    """Check structured parity and bound MCP text to the verified relationships."""
    event = context["event_id"]
    http: WireObject = request(
        f"events/{EXECUTION_SOURCE}/{event}/sources", token=READ_TOKEN
    )
    tool = rpc("tools/call", trace_request(EXECUTION_SOURCE, event))["result"]
    assert tool["isError"] is False
    assert tool["structuredContent"] == http
    original, presentation = (block["text"] for block in tool["content"])
    assert json.loads(original) == http
    lines = presentation.splitlines()
    observed_kinds = [line.split(" ", 1)[0] for line in lines[1:-1]]
    expected_kinds = []
    if http["extraction"]:
        expected_kinds.append("Extraction")
        assert http["extraction"]["event_id"] in lines[1]
        assert http["write"]["event_id"] in lines[1]
    if http["version"]:
        expected_kinds.extend(("Write", "Recall"))
    if http["recall"]:
        expected_kinds.append("Model")
        assert (
            f"zero-based position {http['recall']['position']}" in presentation
        )
    if http["stop"]:
        expected_kinds.append("Evidence")
    assert observed_kinds == expected_kinds
    expected_labels = {
        "Extraction": "same_operation",
        "Write": "captured_version",
        "Recall": "returned_version",
        "Model": "included_fragment",
    }
    assert [
        line.split("[")[-1].removesuffix("]")
        for line in lines[1:-1]
        if line.endswith("]")
    ] == [
        expected_labels[kind] for kind in expected_kinds if kind != "Evidence"
    ]
    assert "task outcome requires independent evidence" in lines[-1]
    return http


def event_reference(source: str, event: WireObject) -> WireObject:
    """Compare trace references with the original Journal event receipt."""
    event_id = event["event_id"]
    row = request(
        f"events/{source}/{event_id}?include_runs=true", token=READ_TOKEN
    )
    return {
        "source_id": source,
        "event_id": event_id,
        "received_at": row["received_at"],
    }


def verify_trace() -> None:
    """Keep the original version and stop at the first unverified edge."""
    operation, write = json.loads(
        FIXTURE.with_name("extraction-observations.json").read_text()
    )["events"]
    operation_id = str(uuid.uuid4())
    operation.update(event_id=str(uuid.uuid4()), operation_id=operation_id)
    write.update(event_id=str(uuid.uuid4()), operation_id=operation_id)
    times = {
        "created_at": "2022-04-02T12:00:00+02:00",
        "updated_at": "2022-04-03T12:30:00+02:00",
    }
    write["payload"]["native_times"] = times
    submit([write])
    version_id = captured_version(write["event_id"])
    hit = {
        "native_id": write["payload"]["native_id"],
        "text": write["payload"]["text"],
        "mutation_event_id": write["event_id"],
    }
    unverified_hit = {**hit, "mutation_event_id": str(uuid.uuid4())}
    context, recall = record_use(unverified_hit, hit, position=1)
    new_write = {
        "event_id": str(uuid.uuid4()),
        "session_id": "subsequent-session",
        "payload": {**write["payload"], "text": "The notebook is now at home."},
    }
    submit([new_write])
    expected = {
        "context": event_reference(EXECUTION_SOURCE, context),
        "recall": {"event": event_reference(SOURCE_ID, recall), "position": 1},
        "version": {
            "version_id": version_id,
            "text": hit["text"],
            "native_times": times,
        },
        "write": event_reference(SOURCE_ID, write),
        "extraction": None,
        "stop": "extraction_unavailable",
    }
    assert read_trace(context) == expected
    # The extraction is received after the model request. Its relationship
    # still belongs on the source side of the presentation.
    submit([operation])
    assert read_trace(context) == {
        **expected,
        "extraction": event_reference(SOURCE_ID, operation),
        "stop": None,
    }

    wrong_session_write = {
        **write,
        "event_id": str(uuid.uuid4()),
        "session_id": "other-write-session",
    }
    submit([wrong_session_write])
    wrong_session_use, _ = record_use(
        {**hit, "mutation_event_id": wrong_session_write["event_id"]}
    )
    wrong_session_trace = read_trace(wrong_session_use)
    assert (
        wrong_session_trace["write"]["event_id"]
        == wrong_session_write["event_id"]
    )
    assert wrong_session_trace["extraction"] is None
    assert wrong_session_trace["stop"] == "extraction_unavailable"

    unknown_version, unknown_recall = record_use(unverified_hit, hit)
    assert read_trace(unknown_version) == {
        "context": event_reference(EXECUTION_SOURCE, unknown_version),
        "recall": {
            "event": event_reference(SOURCE_ID, unknown_recall),
            "position": 0,
        },
        "version": None,
        "write": None,
        "extraction": None,
        "stop": "version_unverified",
    }

    for mismatch in (
        {"recall_session": "other-task-session"},
        {"recall_run": str(uuid.uuid4())},
        {"fragment": "A different fragment."},
        {"position": 1},
    ):
        unmatched, _ = record_use(hit, **mismatch)
        assert read_trace(unmatched) == {
            "context": event_reference(EXECUTION_SOURCE, unmatched),
            "recall": None,
            "version": None,
            "write": None,
            "extraction": None,
            "stop": "recall_unverified",
        }

    verify_access(context, recall)


def verify_access(context: WireObject, recall: WireObject) -> None:
    """Reject wrong event kinds, source scopes, and credentials."""
    event = context["event_id"]
    call = trace_request(EXECUTION_SOURCE, event)
    path = f"events/{EXECUTION_SOURCE}/{event}/sources"
    for token in (None, INGEST_TOKEN, EXECUTION_TOKEN, "wrong"):
        assert request(path, 401, token=token) == {"error": "unauthorized"}
        rpc("tools/call", call, token=token, status=401)

    result = json.loads(FIXTURE.with_name("run-observations.json").read_text())[
        "events"
    ][1]
    for source, identity in (
        ("unregistered-source", event),
        (SOURCE_ID, event),
        (SOURCE_ID, recall["event_id"]),
        (EXECUTION_SOURCE, str(uuid.uuid4())),
        (EXECUTION_SOURCE, result["event_id"]),
    ):
        missing = request(
            f"events/{source}/{identity}/sources", 404, token=READ_TOKEN
        )
        tool = rpc("tools/call", trace_request(source, identity))["result"]
        assert tool["isError"] is True
        assert tool["structuredContent"] == missing == {"error": "not_found"}


if __name__ == "__main__":
    verify_trace()
    print(
        "Memory source smoke passed: exact recall, historical write, extraction, stops, and access."
    )
