"""Verify chunked evidence through an authorized Journal and its native store."""

import hashlib
import json
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

from memscope import MemScope
from memscope.capture.collector import Collector
from memscope.capture.evidence.types import capture_text
from memscope.delivery import http_delivery
from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    context_payload,
    request,
)
from transport.mcp import event_reference, inspect_request, rpc
from transport.sdk import sdk_configuration


def attachment(
    event_id: str, field: str, text: str, *, complete: bool = True
) -> tuple[WireObject, list[WireObject]]:
    """Prepare stable manifest and chunk packets with multibyte boundaries."""
    body = text.encode()
    chunks = [
        {
            "kind": "chunk",
            "event_id": event_id,
            "field": field,
            "index": i,
            "text": text[start : start + 2000],
        }
        for i, start in enumerate(range(0, len(text), 2000))
    ]
    manifest = {
        "kind": "manifest",
        "event_id": event_id,
        "field": field,
        "byte_length": str(len(body)),
        "chunks": len(chunks),
        "sha256": hashlib.sha256(body).hexdigest(),
        "complete": complete,
    }
    return manifest, chunks


def event(
    payload: WireObject, session: str, *, run_id: str | None = None
) -> WireObject:
    """Assign a stable source-local ID to evidence from one task session."""
    observation = {
        "event_id": str(uuid.uuid4()),
        "session_id": session,
        "payload": payload,
    }
    if run_id is not None:
        observation["run_id"] = run_id
    return observation


def content_path(source: str, manifest: WireObject, index: int) -> str:
    """Address content by its immutable parent and field."""
    return f"events/{source}/{manifest['event_id']}/content/{manifest['field']}/{index}"


def read_all(source: str, manifest: WireObject) -> str:
    """Read in order and verify that the original byte sequence survives."""
    fragments: list[str] = []
    for index in range(manifest["chunks"]):
        chunk = request(content_path(source, manifest, index), token=READ_TOKEN)
        assert chunk["index"] == index
        fragments.append(chunk["text"])
    text = "".join(fragments)
    assert hashlib.sha256(text.encode()).hexdigest() == manifest["sha256"]
    return text


def verify_inline_request() -> None:
    """Read a small request through its exact owner in both transports."""
    capture = context_payload()
    raw = '{"model":"test","messages":[{"role":"user","content":"Count my items"}]}'
    capture["request"] = {"status": "available", "text": raw}
    observed = event(
        capture, "inline-request-session", run_id=str(uuid.uuid4())
    )
    request("events", token=EXECUTION_TOKEN, events=[observed])
    field = {"event_id": observed["event_id"], "field": "model_request"}
    http = request(content_path(EXECUTION_SOURCE, field, 0), token=READ_TOKEN)
    reference = event_reference(EXECUTION_SOURCE, observed["event_id"])
    section = {
        "kind": "event_content",
        "field": "model_request",
        "index": 0,
        "maximum_bytes": 4096,
    }
    mcp = rpc("tools/call", inspect_request(reference, section))["result"][
        "structuredContent"
    ]
    assert http == {"index": 0, "text": raw}
    assert mcp == {
        "kind": "event_content",
        "reference": reference["reference"],
        "field": "model_request",
        **http,
    }
    request(content_path(EXECUTION_SOURCE, field, 1), 404, token=READ_TOKEN)
    request(content_path(SOURCE_ID, field, 0), 404, token=READ_TOKEN)


def verify_sdk() -> None:
    """Send large evidence through the actual SDK queue and Journal transport."""
    session = f"content-sdk-{uuid.uuid4()}"
    text = "同一事实 🌱\n" * 5100
    tool_output = "Actual result 🧪\n" * 650
    assert len(text.encode()) > 64 * 1024
    assert 8192 < len(tool_output.encode()) <= 16 * 1024
    with TemporaryDirectory() as directory, sdk_configuration(Path(directory)):
        sdk = MemScope()
        try:
            with sdk.task(session_id=session) as capture:
                capture.record_tool(
                    "report", arguments={"input": "sample"}, result=tool_output
                )
                capture.record_context(text)
                capture.record_result({"answer": text})
            assert capture.run_id and capture.context_events
        finally:
            completion = sdk.finish()
        report = completion[EXECUTION_SOURCE]
        assert report is not None and report.delivery == "drained"
    output = json.dumps(
        {"answer": text}, ensure_ascii=False, separators=(",", ":")
    )
    run = request(f"runs/{EXECUTION_SOURCE}/{capture.run_id}", token=READ_TOKEN)
    [context] = run["contexts"]
    [context_id] = capture.context_events
    result_id = run["result"]["event_id"]
    for section, event_id, field, expected in (
        (context, context_id, "model_request", text),
        (run["result"], result_id, "task_output", output),
    ):
        [summary] = section["contents"]
        assert summary["status"] == "available"
        assert summary["field"] == field
        manifest = {
            **summary,
            "event_id": event_id,
            "sha256": hashlib.sha256(expected.encode()).hexdigest(),
        }
        assert read_all(EXECUTION_SOURCE, manifest) == expected

    [tool] = run["tools"]
    verify_tool_output(tool, tool_output)

    backend = Collector(http_delivery(BASE_URL, INGEST_TOKEN))
    try:
        extraction_id = backend.record_extraction(
            operation_id=str(uuid.uuid4()),
            session_id=session,
            status="returned",
            inputs={
                "new_messages": capture_text(text),
                "recent_messages": capture_text("Earlier message"),
                "existing_memories": capture_text("Earlier memory"),
            },
            output=capture_text("Observed candidates"),
        )
    finally:
        assert backend.close()
    assert extraction_id is not None
    detail = request(f"events/{SOURCE_ID}/{extraction_id}", token=READ_TOKEN)
    [summary] = detail["contents"]
    assert summary["status"] == "available"
    assert summary["field"] == "extraction_new_messages"
    manifest = {
        **summary,
        "event_id": extraction_id,
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
    }
    assert read_all(SOURCE_ID, manifest) == text


def verify_tool_output(tool: WireObject, expected: str) -> None:
    """Read long output from the exact returned operation over both transports."""
    assert tool["status"] == "returned" and tool["tool_name"] == "report"
    assert tool["output"] == {"status": "not_captured"}
    [summary] = tool["contents"]
    event_id = tool["event_id"]
    event_url = f"events/{EXECUTION_SOURCE}/{event_id}"
    detail = request(event_url, token=READ_TOKEN)
    assert detail["contents"] == [summary]
    assert detail["observation"]["payload"]["name"] == "tool"
    assert summary == {
        "field": "tool_output",
        "status": "available",
        "byte_length": str(len(expected.encode())),
        "chunks": 2,
        "received": 2,
    }
    reference = event_reference(EXECUTION_SOURCE, event_id)
    section: WireObject = {
        "kind": "event_content",
        "field": "tool_output",
        "maximum_bytes": 8192,
    }
    fragments: list[str] = []
    for index in range(summary["chunks"]):
        selector = {**section, "index": index}
        observed = request(
            f"{event_url}/content/tool_output/{index}", token=READ_TOKEN
        )
        inspected = rpc("tools/call", inspect_request(reference, selector))[
            "result"
        ]["structuredContent"]
        assert observed["index"] == index
        assert inspected == {
            "kind": "event_content",
            "reference": reference["reference"],
            "field": "tool_output",
            **observed,
        }
        fragments.append(observed["text"])
    assert "".join(fragments).encode() == expected.encode()
    selector = {**section, "index": 0}
    sibling = event_reference(SOURCE_ID, event_id)
    denied = rpc("tools/call", inspect_request(sibling, selector))["result"]
    assert denied["structuredContent"] == {"error": "not_found"}
    wrong_field = {**selector, "field": "model_request"}
    denied = rpc("tools/call", inspect_request(reference, wrong_field))[
        "result"
    ]
    assert denied["structuredContent"] == {"error": "not_found"}
    request(
        f"events/{SOURCE_ID}/{event_id}/content/tool_output/0",
        404,
        token=READ_TOKEN,
    )
    request(f"{event_url}/content/model_request/0", 404, token=READ_TOKEN)
    request(f"{event_url}/content/tool_output/0", 401, token=EXECUTION_TOKEN)
    rpc(
        "tools/call",
        inspect_request(reference, selector),
        token=EXECUTION_TOKEN,
        status=401,
    )


def verify_tool_output_owner() -> None:
    """Require an empty returned Tool Operation slot at content admission."""
    missing = {"status": "not_captured"}
    for status, output in (
        ("failed", missing),
        ("cancelled", missing),
        ("returned", {"status": "available", "text": "inline output"}),
    ):
        operation = event(
            {
                "kind": "operation",
                "name": "tool",
                "status": status,
                "inputs": {"tool_name": "report", "arguments": missing},
                "output": output,
            },
            "tool-output-owner",
            run_id=str(uuid.uuid4()),
        )
        operation["operation_id"] = str(uuid.uuid4())
        manifest, _ = attachment(operation["event_id"], "tool_output", "output")
        request(
            "events",
            400,
            token=EXECUTION_TOKEN,
            events=[operation],
            contents=[manifest],
        )
        request(
            content_path(EXECUTION_SOURCE, manifest, 0), 404, token=READ_TOKEN
        )


def main() -> None:
    """Distinguish complete, partial, duplicate, and unauthorized evidence."""
    run_id = str(uuid.uuid4())
    session = f"content-{run_id}"
    result = event(
        {
            "kind": "task_result",
            "outcome": "completed",
            "output": None,
        },
        session,
        run_id=run_id,
    )
    output = json.dumps({"answer": "證拠🙂" * 7600}, ensure_ascii=False)
    assert len(output.encode()) > 64 * 1024
    result_manifest, result_chunks = attachment(
        result["event_id"], "task_output", output
    )
    context = event(
        context_payload(),
        session,
        run_id=run_id,
    )
    context_text = "observed context 🌱\n" * 800
    context_manifest, context_chunks = attachment(
        context["event_id"], "model_request", context_text
    )
    owners = [result, context]
    manifests = [result_manifest, context_manifest]
    receipts = request(
        "events", token=EXECUTION_TOKEN, events=owners, contents=manifests
    )
    assert (
        request(
            "events", token=EXECUTION_TOKEN, events=owners, contents=manifests
        )
        == receipts
    )
    request("events", 409, token=EXECUTION_TOKEN, events=owners)
    run_path = f"runs/{EXECUTION_SOURCE}/{run_id}"
    through = receipts[-1]["position"]
    fixed_path = f"{run_path}?through={through}"
    summary = request(fixed_path, token=READ_TOKEN)["result"]
    assert summary["outcome"] == "completed"
    assert summary["contents"][0]["status"] == "partial"
    request(
        content_path(EXECUTION_SOURCE, result_manifest, 0),
        404,
        token=READ_TOKEN,
    )

    tail = result_chunks[-1]
    request("events", 404, token=INGEST_TOKEN, contents=[tail])
    for _ in range(2):
        request("events", token=EXECUTION_TOKEN, contents=[tail])
    conflict = {**tail, "text": "conflicting bytes"}
    request("events", 409, token=EXECUTION_TOKEN, contents=[conflict])
    assert (
        request(run_path, token=READ_TOKEN)["result"]["contents"][0]["received"]
        == 1
    )
    for packet in [*reversed(result_chunks[:-1]), *context_chunks[:-1]]:
        request("events", token=EXECUTION_TOKEN, contents=[packet])
    context_tail = context_chunks[-1]
    changed = context_tail["text"].replace("o", "O", 1)
    assert changed != context_tail["text"]
    request(
        "events",
        409,
        token=EXECUTION_TOKEN,
        contents=[{**context_tail, "text": changed}],
    )
    context_summary = request(run_path, token=READ_TOKEN)["contexts"][0][
        "contents"
    ][0]
    assert context_summary["status"] == "partial"
    assert context_summary["received"] == len(context_chunks) - 1
    request("events", token=EXECUTION_TOKEN, contents=[context_tail])
    run = request(fixed_path, token=READ_TOKEN)
    assert run["coverage"]["through"] == through
    assert run["contexts"][0]["contents"][0]["status"] == "available"
    assert run["result"]["contents"][0]["status"] == "available"
    assert read_all(EXECUTION_SOURCE, result_manifest) == output
    assert read_all(EXECUTION_SOURCE, context_manifest) == context_text
    reference = event_reference(EXECUTION_SOURCE, result["event_id"])
    section = {
        "kind": "event_content",
        "field": "task_output",
        "index": 0,
        "maximum_bytes": 8192,
    }
    call = inspect_request(reference, section)
    observed = rpc("tools/call", call)["result"]["structuredContent"]
    observed_chunk = request(
        content_path(EXECUTION_SOURCE, result_manifest, 0), token=READ_TOKEN
    )
    assert observed == {
        "kind": "event_content",
        "reference": reference["reference"],
        "field": "task_output",
        **observed_chunk,
    }
    denied = rpc(
        "tools/call",
        inspect_request(reference, {**section, "maximum_bytes": 1}),
    )["result"]
    assert denied["structuredContent"] == {"error": "content_budget_exceeded"}
    rpc("tools/call", call, token=EXECUTION_TOKEN, status=401)
    for token in (None, INGEST_TOKEN, EXECUTION_TOKEN):
        request(
            content_path(EXECUTION_SOURCE, result_manifest, 0), 401, token=token
        )
    request(content_path(SOURCE_ID, result_manifest, 0), 404, token=READ_TOKEN)
    request(
        content_path(
            EXECUTION_SOURCE, {**result_manifest, "field": "model_request"}, 0
        ),
        404,
        token=READ_TOKEN,
    )

    omitted = {"status": "not_captured"}
    extraction = event(
        {
            "kind": "operation",
            "name": "extract",
            "status": "returned",
            "inputs": dict.fromkeys(
                ("new_messages", "recent_messages", "existing_memories"),
                omitted,
            ),
            "output": omitted,
        },
        session,
    )
    extraction["operation_id"] = str(uuid.uuid4())
    fields = [
        "extraction_new_messages",
        "extraction_recent_messages",
        "extraction_existing_memories",
        "extraction_response",
    ]
    attachments = [
        attachment(
            extraction["event_id"],
            field,
            (field + " 🪴\n") * 850,
            complete=field != "extraction_response",
        )
        for field in fields
    ]
    request(
        "events",
        token=INGEST_TOKEN,
        events=[extraction],
        contents=[manifest for manifest, _ in attachments],
    )
    for manifest, packets in attachments:
        for packet in reversed(packets):
            request("events", token=INGEST_TOKEN, contents=[packet])
        assert (
            read_all(SOURCE_ID, manifest) == (manifest["field"] + " 🪴\n") * 850
        )
    detail = request(
        f"events/{SOURCE_ID}/{extraction['event_id']}", token=READ_TOKEN
    )
    assert {item["field"]: item["status"] for item in detail["contents"]} == {
        field: "partial" if field == "extraction_response" else "available"
        for field in fields
    }
    owner = event_reference(SOURCE_ID, extraction["event_id"])
    inspected = rpc("tools/call", inspect_request(owner))["result"]
    assert inspected["structuredContent"]["contents"] == detail["contents"]
    manifest, chunks = attachments[-1]
    section = {
        "kind": "event_content",
        "field": manifest["field"],
        "index": 0,
        "maximum_bytes": 8192,
    }
    inspected = rpc("tools/call", inspect_request(owner, section))["result"]
    assert inspected["structuredContent"]["text"] == chunks[0]["text"]
    verify_sdk()
    verify_inline_request()
    verify_tool_output_owner()
    print(
        "Journal verified chunked task, model, extraction, and tool evidence."
    )


if __name__ == "__main__":
    main()
