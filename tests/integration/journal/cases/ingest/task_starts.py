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
    request(
        "events",
        400,
        token=EXECUTION_TOKEN,
        events=[{**start, "session_id": None}],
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


if __name__ == "__main__":
    task_starts()
