"""Check trusted operation links and late confirmed writes."""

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
    request,
    submit,
)
from transport.mcp import event_reference, inspect_request, rpc


def extraction_links() -> None:
    """Preserve empty evidence and link only same-session confirmed writes."""
    path = FIXTURE.with_name("extraction-observations.json")
    operation, write = json.loads(path.read_text())["events"]

    def read(event: dict[str, object]) -> dict[str, object]:
        row: dict[str, object] = request(
            f"events/{SOURCE_ID}/{event['event_id']}", token=READ_TOKEN
        )
        return row

    def inspect(event: dict[str, object]) -> WireObject:
        ref = event_reference(SOURCE_ID, str(event["event_id"]))
        result = rpc("tools/call", inspect_request(ref))["result"]
        assert result["isError"] is False and result["content"] == []
        detail: WireObject = result["structuredContent"]
        return detail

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
    assert "related_extraction" not in inspect(wrong_session)
    assert read(operation)["operation_writes"] == {
        "writes": [],
        "truncated": False,
    }

    submit([write])
    written = read(write)
    assert written["operation_event_id"] == operation["event_id"]
    assert inspect(write)["related_extraction"] == {
        "source_id": SOURCE_ID,
        "event_id": written["operation_event_id"],
    }
    extracted = inspect(operation)
    assert "related_extraction" not in extracted
    fields = {item["field"]: item for item in extracted["contents"]}
    assert fields["extraction_recent_messages"]["byte_length"] == "0"
    assert all(item["status"] == "available" for item in fields.values())
    owner = event_reference(SOURCE_ID, operation["event_id"])
    response = operation["payload"]["output"]["text"]
    section = {
        "kind": "event_content",
        "field": "extraction_response",
        "index": 0,
        "maximum_bytes": len(response.encode()),
    }
    result = rpc("tools/call", inspect_request(owner, section))["result"]
    assert result["structuredContent"] == {
        "kind": "event_content",
        "reference": owner["reference"],
        "field": "extraction_response",
        "index": 0,
        "text": response,
    }
    content_path = (
        f"events/{SOURCE_ID}/{operation['event_id']}"
        "/content/extraction_response/0"
    )
    assert request(content_path, token=READ_TOKEN) == {
        "index": 0,
        "text": response,
    }
    for changes, error in (
        ({"index": 1}, "not_found"),
        ({"maximum_bytes": 1}, "content_budget_exceeded"),
        ({"field": "tool_output"}, "not_found"),
    ):
        call = inspect_request(owner, {**section, **changes})
        assert rpc("tools/call", call)["result"]["structuredContent"] == {
            "error": error,
        }
    rpc(
        "tools/call",
        inspect_request(owner, section),
        token=INGEST_TOKEN,
        status=401,
    )
    wrong_source = event_reference(EXECUTION_SOURCE, str(write["event_id"]))
    denied = rpc("tools/call", inspect_request(wrong_source))["result"]
    assert denied["structuredContent"] == {"error": "not_found"}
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
