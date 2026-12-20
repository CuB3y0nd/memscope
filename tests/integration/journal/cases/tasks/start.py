"""Verify authorized task starts, immutable retries, and late arrival."""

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
    context_payload,
    request,
    submit,
)


def task_starts() -> None:
    """Read a late start on an existing run and an omitted input on its own."""
    start, omitted = json.loads(
        FIXTURE.with_name("task-start-observations.json").read_text()
    )["events"]
    path = f"runs/{EXECUTION_SOURCE}/{start['run_id']}"
    before = request(path, token=READ_TOKEN)
    assert before["start"] is None
    assert before["contexts"] and before["result"] is not None

    request("events", 401, token=INGEST_TOKEN, events=[start])
    request(path, 401, token=EXECUTION_TOKEN)
    request(f"runs/{SOURCE_ID}/{start['run_id']}", 404, token=READ_TOKEN)
    request(
        "events",
        409,
        token=EXECUTION_TOKEN,
        events=[{**start, "session_id": "other"}],
    )
    invalid = {
        **start,
        "payload": {
            **start["payload"],
            "input": {"status": "available", "text": "é" * 2049},
        },
    }
    request("events", 400, token=EXECUTION_TOKEN, events=[invalid])

    receipt = submit([start], EXECUTION_TOKEN)
    assert submit([start], EXECUTION_TOKEN) == receipt
    after = request(path, token=READ_TOKEN)
    assert after == {
        **before,
        "start": _start_evidence(start),
        "coverage": {
            **before["coverage"],
            "through": receipt[0]["position"],
        },
    }
    event_path = f"events/{EXECUTION_SOURCE}/{start['event_id']}"
    recorded = request(event_path, token=READ_TOKEN)
    assert recorded["observation"] == start
    assert recorded["position"] == receipt[0]["position"]
    for include_runs in (False, True):
        query = "?include_runs=true" if include_runs else ""
        events = request(f"events{query}", token=READ_TOKEN)["events"]
        assert (
            any(row["observation"] == start for row in events) == include_runs
        )

    conflicting = {
        **start,
        "payload": {**start["payload"], "input": {"status": "not_captured"}},
    }
    duplicate = {**start, "event_id": str(uuid.uuid4())}
    for event in (conflicting, duplicate):
        request("events", 409, token=EXECUTION_TOKEN, events=[event])
    assert request(path, token=READ_TOKEN) == after

    omitted_path = f"runs/{EXECUTION_SOURCE}/{omitted['run_id']}"
    request(omitted_path, 404, token=READ_TOKEN)
    submit([omitted], EXECUTION_TOKEN)
    run = request(omitted_path, token=READ_TOKEN)
    assert run["start"] == _start_evidence(omitted)
    assert not run["contexts"] and run["result"] is None
    # A one-entry observation page cannot hide earlier starts from the task index.
    [latest] = request("events?include_runs=true&limit=1", token=READ_TOKEN)[
        "events"
    ]
    assert latest["observation"] == omitted
    request("tasks", 401, token=EXECUTION_TOKEN)
    listed = request("tasks", token=READ_TOKEN)
    assert listed["through"] == run["coverage"]["through"]
    tasks = {
        task["run_id"]: task
        for task in listed["tasks"]
        if task["source_id"] == EXECUTION_SOURCE
    }
    assert tasks[start["run_id"]]["input"] == start["payload"]["input"]
    assert tasks[start["run_id"]]["outcome"] == before["result"]["outcome"]
    assert tasks[omitted["run_id"]]["outcome"] is None
    [identity_claim] = json.loads(
        FIXTURE.with_name("task-authentication-observations.json").read_text()
    )["events"]
    request("events", 401, token=EXECUTION_TOKEN, events=[identity_claim])
    request(
        f"runs/{EXECUTION_SOURCE}/{identity_claim['run_id']}",
        404,
        token=READ_TOKEN,
    )
    print(
        "Task starts passed: late and standalone starts, scoped reads, bounds, retries, and conflicts."
    )


def _start_evidence(event: dict[str, object]) -> dict[str, object]:
    payload = event["payload"]
    assert isinstance(payload, dict)
    return {"event_id": event["event_id"], "input": payload["input"]}


def unbound_session_and_tool() -> None:
    """Preserve absent session, supported date, and a generic tool call."""
    run_id = str(uuid.uuid4())
    event_id = str(uuid.uuid4())
    basis = {
        "source_id": EXECUTION_SOURCE,
        "event_id": event_id,
        "fields": {"date": "/conditions/as~1of"},
    }
    start: WireObject = {
        "run_id": run_id,
        "event_id": event_id,
        "session_id": None,
        "request_context": {
            "business_time": {"date": "2024-03-05", "basis": basis}
        },
        "payload": {
            "kind": "task_started",
            "input": {
                "status": "available",
                "text": json.dumps(
                    {
                        "request_id": "client-request",
                        "conditions": {"as/of": "2024-03-05"},
                    }
                ),
            },
        },
    }
    tool = {
        "run_id": run_id,
        "event_id": str(uuid.uuid4()),
        "operation_id": str(uuid.uuid4()),
        "session_id": None,
        "payload": {
            "kind": "operation",
            "name": "tool",
            "status": "returned",
            "inputs": {
                "tool_name": "inventory-count",
                "arguments": {
                    "status": "available",
                    "text": '{"values":[1,2]}',
                },
            },
            "output": {"status": "available", "text": "2"},
        },
    }
    request("events", 401, token=INGEST_TOKEN, events=[tool])
    receipts = submit([start, tool], EXECUTION_TOKEN)
    path = f"runs/{EXECUTION_SOURCE}/{run_id}"
    earlier = request(
        f"{path}?through={receipts[0]['position']}", token=READ_TOKEN
    )
    current = request(path, token=READ_TOKEN)
    assert current["session_id"] is None
    assert (
        current["start"]["business_time"]
        == start["request_context"]["business_time"]
    )
    assert earlier["tools"] == []
    [observed_tool] = current["tools"]
    assert observed_tool["event_id"] == tool["event_id"]
    assert observed_tool["tool_name"] == "inventory-count"
    assert observed_tool["output"]["text"] == "2"
    assert current["result"] is None

    recall = {
        "event_id": str(uuid.uuid4()),
        "operation_id": str(uuid.uuid4()),
        "run_id": run_id,
        "session_id": None,
        "payload": {
            "kind": "retrieval",
            "query": "Count the inventory",
            "hits": [
                {
                    "native_id": "inventory",
                    "text": "Two items",
                    "native_revision": None,
                }
            ],
        },
    }
    origin = {
        "source_id": SOURCE_ID,
        "event_id": recall["event_id"],
        "position": 0,
        "native_id": "inventory",
    }
    payload = context_payload("Two items", origin)
    payload["memories"][0]["sources"].append(
        {**origin, "native_id": "another-record"}
    )
    context = {
        "event_id": str(uuid.uuid4()),
        "run_id": run_id,
        "session_id": None,
        "payload": payload,
    }
    before_recall = submit([context], EXECUTION_TOKEN)[0]["position"]
    submit([recall], INGEST_TOKEN)
    early = request(f"{path}?through={before_recall}", token=READ_TOKEN)
    late = request(path, token=READ_TOKEN)
    assert early["contexts"][0]["memories"][0]["sources"] == [None, None]
    assert late["contexts"][0]["memories"][0]["sources"] == [
        {
            "source_id": SOURCE_ID,
            "event_id": recall["event_id"],
            "position": 0,
            "version_id": None,
        },
        None,
    ]


if __name__ == "__main__":
    task_starts()
    unbound_session_and_tool()
