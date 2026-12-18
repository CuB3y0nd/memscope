"""Prepare exact event subjects shared by unrelated check scenarios."""

import uuid

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    WireObject,
    request,
    submit,
)


def identity() -> str:
    """Generate a new distinct request, event, or task identity."""
    return str(uuid.uuid4())


def task(outcome: str = "completed", output: object = None) -> WireObject:
    """Ingest an exact task terminal event under the disposable Execution Hook."""
    event = identity()
    submit(
        [
            {
                "event_id": event,
                "run_id": identity(),
                "payload": {
                    "kind": "task_result",
                    "outcome": outcome,
                    "output": output,
                },
            }
        ],
        EXECUTION_TOKEN,
    )
    return {"source_id": EXECUTION_SOURCE, "event_id": event}


def run_body(
    approval: WireObject, subject: WireObject, **fields: object
) -> WireObject:
    """Use one actual subject and explicit observed input precondition."""
    return {
        "check": approval,
        "subject": subject,
        "request_id": identity(),
        "expected_input": None,
        **fields,
    }


def read_result(registration: WireObject) -> WireObject:
    """Read the exact result assigned by Core through ordinary HTTP."""
    result: object = request(
        f"checks/{registration['check_id']}", token=READ_TOKEN
    )
    assert isinstance(result, dict)
    return result
