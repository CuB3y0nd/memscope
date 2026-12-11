"""Verify that MCP and HTTP resolve the same immutable Journal evidence."""

import json
import urllib.error
import urllib.request
import uuid

from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    OPENER,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    captured_version,
    request,
)

PROTOCOL_VERSION = "2025-11-25"


def rpc(
    method: str,
    params: WireObject | None = None,
    *,
    token: str | None = READ_TOKEN,
    status: int = 200,
    notification: bool = False,
    extra_headers: dict[str, str] | None = None,
) -> WireObject:
    """Send one Streamable HTTP message and verify its transport status."""
    message: WireObject = {"jsonrpc": "2.0", "method": method}
    if not notification:
        message["id"] = 1
    if params is not None:
        message["params"] = params
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": PROTOCOL_VERSION,
    }
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    headers.update(extra_headers or {})
    req = urllib.request.Request(
        f"{BASE_URL}/mcp", data=json.dumps(message).encode(), headers=headers
    )
    try:
        response = OPENER.open(req, timeout=5)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        assert response.status == status, (method, status, response.status)
        assert response.headers["Cache-Control"] == "no-store"
        assert "Mcp-Session-Id" not in response.headers
        if status == 401:
            assert response.headers["WWW-Authenticate"] == "Bearer"
        if status != 200:
            return {}
        assert response.headers.get_content_type() == "application/json"
        result = json.load(response)
        assert isinstance(result, dict) and result["id"] == 1
        return result


def event_reference(source: str, event: str) -> WireObject:
    """Build one typed EventRef exactly as returned by the evidence query."""
    return {
        "kind": "event",
        "reference": {"source_id": source, "event_id": event},
    }


def memory_reference(
    source: str, native_id: str, version_id: str
) -> WireObject:
    """Bind the native key and immutable version in one tool parameter."""
    return {
        "kind": "memory",
        "reference": {
            "key": {
                "source_id": source,
                "native_key": {"kind": "id", "id": native_id},
            },
            "version_id": version_id,
        },
    }


def inspect_request(
    reference: WireObject, section: WireObject | None = None
) -> WireObject:
    """Build a typed evidence lookup with an optional content selection."""
    arguments = {"reference": reference}
    if section is not None:
        arguments["section"] = section
    return {"name": "inspect_evidence", "arguments": arguments}


def search_request(query: str) -> WireObject:
    """Build a literal memory search matching the MCP tool input schema."""
    return {"name": "search_memories", "arguments": {"query": query}}


def rejects(response: WireObject) -> None:
    """Require a rejected MCP message or tool call with no evidence body."""
    assert "error" in response or response["result"]["isError"] is True


def verify_run_queries() -> None:
    """Verify authorized run pointers without sending the recorded content."""
    observed = json.loads(
        FIXTURE.with_name("run-observations.json").read_text()
    )
    run_id = observed["events"][0]["run_id"]
    starts = json.loads(
        FIXTURE.with_name("task-start-observations.json").read_text()
    )
    partial_id = starts["events"][1]["run_id"]

    for identity in (run_id, partial_id):
        call = inspect_request({"kind": "run", "run_id": identity})
        path = f"runs/{EXECUTION_SOURCE}/{identity}"
        http = request(path, token=READ_TOKEN)
        tool = rpc("tools/call", call)["result"]
        assert tool["isError"] is False
        run = tool["structuredContent"]
        assert run["kind"] == "run" and run["run_id"] == identity
        assert run["coverage"] == http["coverage"]
        assert [item["reference"]["event_id"] for item in run["contexts"]] == [
            item["event_id"] for item in http["contexts"]
        ]
        assert [item["event_id"] for item in run["recalls"]] == [
            item["event_id"] for item in http["recalls"]["searches"]
        ]
        assert all("fragment" not in item for item in run["contexts"])
        assert run["contexts_truncated"] == http["contexts_truncated"]
        if identity == run_id:
            assert run["contexts"][0]["retrieval"]["version_id"]
            assert run["result"]["outcome"] == http["result"]["outcome"]
            assert "output" not in run["result"]
        else:
            assert not run["contexts"] and run["result"] is None
        for token in (None, INGEST_TOKEN, EXECUTION_TOKEN, "invalid"):
            request(path, 401, token=token)
            rpc("tools/call", call, token=token, status=401)

    missing = str(uuid.uuid4())
    request(f"runs/{EXECUTION_SOURCE}/{missing}", 404, token=READ_TOKEN)
    denied = rpc(
        "tools/call", inspect_request({"kind": "run", "run_id": missing})
    )
    assert denied["result"]["structuredContent"] == {"error": "not_found"}
    for invalid in (
        {"kind": "run"},
        {"kind": "run", "run_id": 42},
        {"kind": "run", "run_id": run_id, "source_id": "other"},
    ):
        rejects(rpc("tools/call", inspect_request(invalid)))


def verify_search(region_query: WireObject) -> None:
    """Compare literal candidates while retaining bodies only on HTTP."""
    search_path = "memories/search"
    matches = request(search_path, body=region_query, token=READ_TOKEN)
    assert matches["truncated"] is False
    assert all(
        region_query["query"].lower() in row["text"].lower()
        for row in matches["versions"]
    )
    result = rpc("tools/call", search_request(region_query["query"]))["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == {
        "versions": [
            {
                "reference": memory_reference(
                    row["source_id"], row["native_id"], row["version_id"]
                )["reference"],
                "captured_by": {
                    "source_id": row["source_id"],
                    "event_id": row["captured_by"],
                },
            }
            for row in matches["versions"]
        ],
        "truncated": False,
    }
    assert result["content"] == []
    empty = {"versions": [], "truncated": False}
    assert request(search_path, body={"query": "%"}, token=READ_TOKEN) == empty
    assert (
        rpc("tools/call", search_request("%"))["result"]["structuredContent"]
        == empty
    )
    for token in (None, INGEST_TOKEN, "invalid"):
        assert request(search_path, 401, token=token, body={}) == {
            "error": "unauthorized"
        }
        rpc("tools/call", search_request("west"), token=token, status=401)
    for invalid in ({}, {"query": None}, {"query": "x", "extra": 1}):
        assert request(search_path, 400, body=invalid, token=READ_TOKEN) == {
            "error": "invalid_search_query"
        }
        rejects(
            rpc("tools/call", {"name": "search_memories", "arguments": invalid})
        )
    for query in ("", "x" * 129, "\0"):
        assert request(
            search_path, 400, body={"query": query}, token=READ_TOKEN
        ) == {"error": "invalid_search_query"}
        result = rpc("tools/call", search_request(query))["result"]
        assert result["structuredContent"] == {"error": "invalid_search_query"}


def verify_history() -> None:
    """Verify discovery, exact evidence, denial paths, and absence of writes."""
    write = json.loads(FIXTURE.read_text())["events"][0]
    version_id = captured_version(write["event_id"])
    native_id = write["payload"]["native_id"]
    reference = memory_reference(SOURCE_ID, native_id, version_id)
    capture = event_reference(SOURCE_ID, write["event_id"])
    region_query = {"query": "east region"}
    matches = request("memories/search", token=READ_TOKEN, body=region_query)
    assert any(row["source_id"] == SOURCE_ID for row in matches["versions"])
    events = request("events", token=READ_TOKEN)
    initialize = {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "memscope-integration", "version": "1"},
    }
    for token in (None, INGEST_TOKEN, "invalid"):
        rpc("initialize", initialize, token=token, status=401)
        rpc("tools/list", token=token, status=401)
        rpc("tools/call", inspect_request(reference), token=token, status=401)
        rpc("tools/call", search_request("west"), token=token, status=401)
    for headers in (
        {"Origin": "https://external.invalid"},
        {"Host": "external.invalid"},
    ):
        rpc(
            "tools/call",
            inspect_request(reference),
            status=403,
            extra_headers=headers,
        )

    info = rpc("initialize", initialize)["result"]
    assert info["serverInfo"]["name"] == "memscope"
    assert info["protocolVersion"] == PROTOCOL_VERSION
    rpc("notifications/initialized", notification=True, status=202)
    tools = {
        tool["name"]: tool for tool in rpc("tools/list")["result"]["tools"]
    }
    assert set(tools) == {"inspect_evidence", "search_memories"}
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools.values())
    schema = tools["inspect_evidence"]["inputSchema"]
    assert schema["required"] == ["reference"]
    assert schema["additionalProperties"] is False
    assert tools["search_memories"]["inputSchema"]["required"] == ["query"]

    observed = request(f"memory-versions/{version_id}", token=READ_TOKEN)
    assert observed["captured_by"] == write["event_id"]
    assert observed["version_id"] != observed["captured_by"]
    assert observed["text"] == write["payload"]["text"]
    for _ in range(2):
        result = rpc(
            "tools/call",
            inspect_request(reference),
            extra_headers={"Origin": BASE_URL},
        )["result"]
        assert result["isError"] is False
        assert result["structuredContent"] == {
            "kind": "memory",
            "reference": reference["reference"],
            "captured_by": capture["reference"],
            "native_times": write["payload"]["native_times"],
            "previous": None,
            "byte_length": str(len(observed["text"].encode())),
        }
        assert result["content"] == []
    http_event = request(
        f"events/{SOURCE_ID}/{write['event_id']}", token=READ_TOKEN
    )
    result = rpc("tools/call", inspect_request(capture))["result"]
    assert result["structuredContent"] == {
        "kind": "event",
        "reference": capture["reference"],
        "event_kind": "mutation",
        "position": http_event["position"],
        "received_at": http_event["received_at"],
        "run_id": http_event["observation"].get("run_id"),
        "contents": [],
    }
    excerpt = rpc(
        "tools/call",
        inspect_request(reference, {"kind": "memory_text", "maximum_bytes": 3}),
    )["result"]
    assert excerpt["structuredContent"] == {
        "kind": "memory_text",
        "reference": reference["reference"],
        "text": observed["text"][:3],
        "truncated": True,
    }
    for invalid in (
        memory_reference(SOURCE_ID, native_id, str(uuid.uuid4())),
        memory_reference("unregistered-source", native_id, version_id),
        memory_reference(SOURCE_ID, "different-native-record", version_id),
        event_reference("unregistered-source", write["event_id"]),
    ):
        denied = rpc("tools/call", inspect_request(invalid))["result"]
        assert denied["structuredContent"] == {"error": "not_found"}
    for invalid in (
        {},
        {"reference": {"kind": "memory", "version_id": version_id}},
        {
            "reference": capture,
            "section": {"kind": "memory_text", "maximum_bytes": 3},
        },
        {
            "reference": reference,
            "section": {"kind": "memory_text", "maximum_bytes": 0},
        },
    ):
        rejects(
            rpc(
                "tools/call", {"name": "inspect_evidence", "arguments": invalid}
            )
        )
    rejects(
        rpc(
            "tools/call",
            {"name": "append", "arguments": {"version_id": version_id}},
        )
    )
    rpc(
        "tools/call",
        inspect_request(memory_reference(SOURCE_ID, native_id, "x" * 16384)),
        status=413,
    )

    verify_run_queries()
    verify_search(region_query)
    assert request("events", token=READ_TOKEN) == events
    assert (
        request("memories/search", token=READ_TOKEN, body=region_query)
        == matches
    )
    print(
        "MCP smoke passed: typed metadata, bounded content, search parity, and denied reads."
    )


if __name__ == "__main__":
    verify_history()
