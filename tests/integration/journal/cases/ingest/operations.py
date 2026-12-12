"""Check trusted operation links and late confirmed writes."""

import json
import uuid

from transport.http import (
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    request,
    submit,
)


def extraction_links() -> None:
    """Preserve empty evidence and link only same-session confirmed writes."""
    path = FIXTURE.with_name("extraction-observations.json")
    operation, write = json.loads(path.read_text())["events"]

    def read(event: dict[str, object]) -> dict[str, object]:
        row: dict[str, object] = request(
            f"events/{SOURCE_ID}/{event['event_id']}", token=READ_TOKEN
        )
        return row

    request("events", 401, token=EXECUTION_TOKEN, events=[operation])
    receipt = submit([operation])
    assert submit([operation]) == receipt
    duplicate = {**operation, "event_id": str(uuid.uuid4())}
    request("events", 409, token=INGEST_TOKEN, events=[duplicate])
    assert read(operation)["observation"] == operation
    assert read(operation)["operation_writes"] == {
        "writes": [],
        "truncated": False,
    }

    wrong_session = {
        **write,
        "event_id": str(uuid.uuid4()),
        "session_id": "other-session",
    }
    submit([wrong_session])
    assert "operation_event_id" not in read(wrong_session)
    assert read(operation)["operation_writes"] == {
        "writes": [],
        "truncated": False,
    }

    submit([write])
    written = read(write)
    assert written["operation_event_id"] == operation["event_id"]
    assert read(operation)["operation_writes"] == {
        "writes": [
            {
                "version_id": written["observed_version_id"],
                "text": write["payload"]["text"],
            }
        ],
        "truncated": False,
    }

    invalid = {
        **operation,
        "event_id": str(uuid.uuid4()),
        "operation_id": str(uuid.uuid4()),
        "payload": {**operation["payload"], "status": "failed"},
    }
    request("events", 400, token=INGEST_TOKEN, events=[invalid])
    oversized = {
        **invalid,
        "payload": {
            **operation["payload"],
            "output": {"status": "available", "text": "x" * 4097},
        },
    }
    request("events", 400, token=INGEST_TOKEN, events=[oversized])


def partial_commit() -> None:
    """Require real call identity even when a committed delete precedes failure."""
    write, deletion = json.loads(
        FIXTURE.with_name("deletion-observations.json").read_text()
    )["events"]
    for original in (write, deletion):
        invalid = {**original, "event_id": str(uuid.uuid4())}
        del invalid["operation_id"]
        request("events", 400, token=INGEST_TOKEN, events=[invalid])
    missing_kind = {**write, "payload": dict(write["payload"])}
    del missing_kind["payload"]["change"]
    request("events", 422, token=INGEST_TOKEN, events=[missing_kind])
    deletion, failure = json.loads(
        FIXTURE.with_name("partial-deletion.json").read_text()
    )["events"]
    wrong_run = {
        **deletion,
        "event_id": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
    }
    submit([deletion, wrong_run])
    request("events", 401, token=EXECUTION_TOKEN, events=[failure])
    receipt = submit([failure])
    assert submit([failure]) == receipt
    other = request(
        f"events/{SOURCE_ID}/{wrong_run['event_id']}", token=READ_TOKEN
    )
    assert "failure_event_id" not in other
    path = f"events/{SOURCE_ID}/{deletion['event_id']}"
    assert (
        request(path, token=READ_TOKEN)["failure_event_id"]
        == failure["event_id"]
    )


if __name__ == "__main__":
    partial_commit()
    extraction_links()
