"""Check trusted operation links and late confirmed writes."""

import json
import time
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


def verify_source_fidelity_gap(write: WireObject) -> None:
    """A confirmed write needs the complete provider request before independent review."""
    settings = {
        "request_id": str(uuid.uuid4()),
        "preset": "source_fidelity",
        "name": "Test source fidelity",
        "question": {"kind": "preset"},
        "source_id": SOURCE_ID,
        "mode": "selected",
        "investigation": {"trigger": "manual", "initial_evidence": []},
        "replaces": None,
    }
    request("checks/approvals", 403, body=settings, token=EXECUTION_TOKEN)
    approval = request("checks/approvals", 201, body=settings, token=READ_TOKEN)
    assert (
        request("checks/approvals", 201, body=settings, token=READ_TOKEN)
        == approval
    )
    subject = {"source_id": SOURCE_ID, "event_id": write["event_id"]}
    selection = {"check": approval, "subject": subject}
    prepared = request("checks/prepare", body=selection, token=READ_TOKEN)
    assert prepared["can_run"] and prepared["gaps"]
    preview = request(
        "checks/preview",
        token=READ_TOKEN,
        body={"approval": settings, "subject": subject},
    )
    assert prepared["preview"] == preview
    assert preview["requests"] == 0 and preview["gaps"] == prepared["gaps"]

    def run() -> WireObject:
        result: WireObject = request(
            "checks",
            202,
            token=READ_TOKEN,
            body={
                **selection,
                "request_id": str(uuid.uuid4()),
                "expected_input": None,
            },
        )
        return result

    attempt = run()
    assert attempt["status"] == "evaluated" and attempt["job_id"] is None
    checked = request(f"checks/{attempt['check_id']}", token=READ_TOKEN)
    assert checked["outcome"] == "inconclusive" and checked["gaps"]
    assert run() == attempt
    request("checks/approvals/revoke", 200, body=approval, token=READ_TOKEN)

    automatic = request(
        "checks/approvals",
        201,
        token=READ_TOKEN,
        body={
            **settings,
            "request_id": str(uuid.uuid4()),
            "mode": "continuous",
            "question": {
                "kind": "custom",
                "text": "Does the memory preserve the original speaker?",
            },
        },
    )
    later = {
        **write,
        "event_id": str(uuid.uuid4()),
        "operation_id": str(uuid.uuid4()),
        "producer_epoch": str(uuid.uuid4()),
        "payload": {
            **write["payload"],
            "native_id": "registered-check-new-write",
        },
    }
    direct = {
        **later,
        "event_id": str(uuid.uuid4()),
        "operation_id": str(uuid.uuid4()),
        "producer_epoch": str(uuid.uuid4()),
        "payload": {**write["payload"], "native_id": "direct-write"},
    }
    del direct["payload"]["extraction_event_id"]
    submit([direct, later])
    new_selection = {
        "check": automatic,
        "subject": {"source_id": SOURCE_ID, "event_id": later["event_id"]},
    }
    for _ in range(30):
        prepared = request(
            "checks/prepare", body=new_selection, token=READ_TOKEN
        )
        if prepared["registration"] is not None:
            break
        time.sleep(0.1)
    automatic_attempt = prepared["registration"]
    assert automatic_attempt["status"] == "evaluated"
    assert (
        request(f"checks/{automatic_attempt['check_id']}", token=READ_TOKEN)[
            "outcome"
        ]
        == "inconclusive"
    )
    direct_preparation = request(
        "checks/prepare",
        body={
            "check": automatic,
            "subject": {"source_id": SOURCE_ID, "event_id": direct["event_id"]},
        },
        token=READ_TOKEN,
    )
    assert direct_preparation["registration"] is None
    request(
        "checks/prepare",
        404,
        body={**selection, "check": automatic},
        token=READ_TOKEN,
    )
    request("checks/approvals/revoke", 200, body=automatic, token=READ_TOKEN)


def verify_inline_extraction(operation: WireObject, detail: WireObject) -> None:
    """Read each observed field explicitly within its own content budget."""
    owner = event_reference(SOURCE_ID, operation["event_id"])
    payload = operation["payload"]
    recorded = {
        **{
            f"extraction_{name}": value["text"]
            for name, value in payload["inputs"].items()
        },
        "extraction_response": payload["output"]["text"],
    }
    assert set(recorded) == {item["field"] for item in detail["contents"]}
    section = {"kind": "event_content", "index": 0, "maximum_bytes": 1}
    for item in detail["contents"]:
        field = item["field"]
        expected = recorded[field]
        length = len(expected.encode())
        assert (
            item["byte_length"] == str(length) and item["status"] == "available"
        )
        assert item["received"] == item["chunks"] == 1
        selection = {**section, "field": field, "maximum_bytes": max(length, 1)}
        result = rpc("tools/call", inspect_request(owner, selection))["result"]
        path = f"events/{SOURCE_ID}/{operation['event_id']}/content/{field}/0"
        content = request(path, token=READ_TOKEN)
        assert content == {"index": 0, "text": expected}
        assert result["structuredContent"] == {
            "kind": "event_content",
            "reference": owner["reference"],
            "field": field,
            **content,
        }
    response = {**section, "field": "extraction_response"}
    for selection, error in (
        (response, "content_budget_exceeded"),
        ({**response, "index": 1}, "not_found"),
        ({**response, "field": "tool_output"}, "not_found"),
    ):
        call = inspect_request(owner, selection)
        assert rpc("tools/call", call)["result"]["structuredContent"] == {
            "error": error,
        }
    rpc(
        "tools/call",
        inspect_request(owner, response),
        token=INGEST_TOKEN,
        status=401,
    )


def verify_incomplete_extraction(operation: WireObject) -> None:
    """Keep a captured prefix distinct from an unavailable field."""
    payload = operation["payload"]
    operation = {
        **operation,
        "event_id": str(uuid.uuid4()),
        "operation_id": str(uuid.uuid4()),
        "producer_epoch": str(uuid.uuid4()),
        "session_id": "incomplete-extraction",
        "payload": {
            **payload,
            "inputs": {
                **payload["inputs"],
                "new_messages": {"status": "truncated", "text": "Prefix"},
                "recent_messages": {"status": "unavailable"},
            },
        },
    }
    submit([operation])
    owner = event_reference(SOURCE_ID, operation["event_id"])
    detail = rpc("tools/call", inspect_request(owner))["result"][
        "structuredContent"
    ]
    fields = {item["field"]: item for item in detail["contents"]}
    assert fields["extraction_new_messages"]["status"] == "partial"
    assert "extraction_recent_messages" not in fields
    section = {"kind": "event_content", "index": 0, "maximum_bytes": 6}
    actual = rpc(
        "tools/call",
        inspect_request(owner, {**section, "field": "extraction_new_messages"}),
    )["result"]["structuredContent"]
    assert actual["text"] == "Prefix"
    missing = rpc(
        "tools/call",
        inspect_request(
            owner, {**section, "field": "extraction_recent_messages"}
        ),
    )["result"]["structuredContent"]
    assert missing == {"error": "not_found"}


def verify_late_extraction(operation: WireObject, write: WireObject) -> None:
    """Resolve the same capture after its associated operation arrives."""
    scope = {
        "operation_id": str(uuid.uuid4()),
        "session_id": "late-extraction",
        "producer_epoch": str(uuid.uuid4()),
    }
    operation = {**operation, **scope, "event_id": str(uuid.uuid4())}
    write = {
        **write,
        **scope,
        "event_id": str(uuid.uuid4()),
        "payload": {
            **write["payload"],
            "extraction_event_id": operation["event_id"],
        },
    }
    submit([write])
    call = inspect_request(event_reference(SOURCE_ID, write["event_id"]))
    path = f"events/{SOURCE_ID}/{write['event_id']}"
    before = rpc("tools/call", call)["result"]["structuredContent"]
    assert "related_extraction" not in before
    assert "operation_event_id" not in request(path, token=READ_TOKEN)
    submit([operation])
    after = rpc("tools/call", call)["result"]["structuredContent"]
    original = request(path, token=READ_TOKEN)["operation_event_id"]
    assert original == operation["event_id"]
    assert after == {
        **before,
        "related_extraction": {"source_id": SOURCE_ID, "event_id": original},
    }


def extraction_links() -> None:
    """Resolve the original extraction only within the verified producer scope."""
    path = FIXTURE.with_name("extraction-observations.json")
    operation, write, unlinked = json.loads(path.read_text())["events"]
    operation.update(producer_epoch=str(uuid.uuid4()), sequence="2")
    write.update(producer_epoch=operation["producer_epoch"], sequence="5")
    unlinked.update(producer_epoch=operation["producer_epoch"], sequence="6")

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
        "sequence": "3",
    }
    submit([wrong_session])
    assert "operation_event_id" not in read(wrong_session)
    assert "related_extraction" not in inspect(wrong_session)
    unknown_origin = {
        **write,
        "event_id": str(uuid.uuid4()),
        "sequence": "4",
        "payload": {
            **write["payload"],
            "extraction_event_id": str(uuid.uuid4()),
        },
    }
    submit([unknown_origin])
    assert "operation_event_id" not in read(unknown_origin)
    before_extraction = {
        **write,
        "event_id": str(uuid.uuid4()),
        "sequence": "1",
    }
    submit([before_extraction])
    assert "operation_event_id" not in read(before_extraction)
    wrong_epoch = {
        **write,
        "event_id": str(uuid.uuid4()),
        "producer_epoch": str(uuid.uuid4()),
    }
    submit([wrong_epoch])
    assert "operation_event_id" not in read(wrong_epoch)
    missing_order = {**write, "event_id": str(uuid.uuid4())}
    del missing_order["sequence"]
    submit([missing_order, unlinked])
    for incomplete in (missing_order, unlinked):
        assert "observed_version_id" in read(incomplete)
        assert "operation_event_id" not in read(incomplete)
        assert "related_extraction" not in inspect(incomplete)
    assert read(operation)["operation_writes"] == {
        "writes": [],
        "truncated": False,
    }

    submit([write])
    written = read(write)
    assert written["operation_event_id"] == operation["event_id"]
    verify_source_fidelity_gap(write)
    assert inspect(write)["related_extraction"] == {
        "source_id": SOURCE_ID,
        "event_id": written["operation_event_id"],
    }
    extracted = inspect(operation)
    assert "related_extraction" not in extracted
    verify_inline_extraction(operation, extracted)
    verify_incomplete_extraction(operation)
    verify_late_extraction(operation, write)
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
