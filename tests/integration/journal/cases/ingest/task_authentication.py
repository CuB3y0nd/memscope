"""Check task identity admission and historical reads through the Journal API."""

import json
import uuid

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    request,
    submit,
)


def task_authentication() -> None:
    """Verify a registered issuer and method and reject other sources or events."""
    [start] = json.loads(
        FIXTURE.with_name("task-authentication-observations.json").read_text()
    )["events"]
    identity = start["authentication"]
    authority = {
        "issuer": identity["principal"]["issuer"],
        "method": identity["method"],
    }
    sources = request("sources", token=READ_TOKEN)
    assert sources["execution_authentication"] == authority
    path = f"runs/{EXECUTION_SOURCE}/{start['payload']['run_id']}"
    event_path = (
        f"events/{EXECUTION_SOURCE}/{start['event_id']}?include_runs=true"
    )

    request("events", 401, token=INGEST_TOKEN, events=[start])
    wrong_issuer = {
        **identity,
        "principal": {**identity["principal"], "issuer": "another-issuer"},
    }
    wrong_method = {**identity, "method": "another_method"}
    for denied in (wrong_issuer, wrong_method):
        # A batch with an unauthorized claim must commit none of its events.
        request(
            "events",
            401,
            token=EXECUTION_TOKEN,
            events=[start, {**start, "authentication": denied}],
        )
        request(path, 404, token=READ_TOKEN)

    for subject in ("", "é" * 65, "user\u0085test"):
        invalid = {
            **identity,
            "principal": {**identity["principal"], "subject": subject},
        }
        request(
            "events",
            400,
            token=EXECUTION_TOKEN,
            events=[{**start, "authentication": invalid}],
        )

    result = {
        **start,
        "event_id": str(uuid.uuid4()),
        "payload": {
            "kind": "task_result",
            "run_id": start["payload"]["run_id"],
            "outcome": "completed",
        },
    }
    request("events", 401, token=EXECUTION_TOKEN, events=[result])

    receipt = submit([start], EXECUTION_TOKEN)
    assert submit([start], EXECUTION_TOKEN) == receipt
    request(path, 401, token=EXECUTION_TOKEN)
    assert request(path, token=READ_TOKEN)["start"] == {
        "event_id": start["event_id"],
        "input": start["payload"]["input"],
        "authentication": identity,
    }
    changed = {
        **identity,
        "principal": {**identity["principal"], "subject": "different-user"},
    }
    request(
        "events",
        409,
        token=EXECUTION_TOKEN,
        events=[{**start, "authentication": changed}],
    )
    assert request(event_path, token=READ_TOKEN)["observation"] == start
    print(
        "Task authentication passed: scoped admission, replay, and immutable basis."
    )


if __name__ == "__main__":
    task_authentication()
