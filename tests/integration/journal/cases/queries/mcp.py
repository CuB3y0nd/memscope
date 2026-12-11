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


def inspect_request(version_id: str) -> WireObject:
    """Build an exact lookup matching the MCP tool input schema."""
    return {"name": "inspect_memory", "arguments": {"version_id": version_id}}


def search_request(query: str) -> WireObject:
    """Build a literal memory search matching the MCP tool input schema."""
    return {"name": "search_memories", "arguments": {"query": query}}


def history_request(
    version_id: str, *, limit: int | None = None, after: str | None = None
) -> WireObject:
    """Build an observed-history read matching the MCP tool input schema."""
    arguments: WireObject = {"version_id": version_id}
    if limit is not None:
        arguments["limit"] = limit
    if after is not None:
        arguments["after"] = after
    return {"name": "list_memory_history", "arguments": arguments}


def verify_run_queries() -> None:
    """Compare complete and partial Run evidence and denial across transports."""
    observed = json.loads(
        FIXTURE.with_name("run-observations.json").read_text()
    )
    run_id = observed["events"][0]["payload"]["run_id"]
    starts = json.loads(
        FIXTURE.with_name("task-start-observations.json").read_text()
    )
    partial_id = starts["events"][1]["payload"]["run_id"]

    def inspect_run(source: str, identity: str) -> WireObject:
        return {
            "name": "inspect_run",
            "arguments": {"source_id": source, "run_id": identity},
        }

    for identity in (run_id, partial_id):
        call = inspect_run(EXECUTION_SOURCE, identity)
        path = f"runs/{EXECUTION_SOURCE}/{identity}"
        http = request(path, token=READ_TOKEN)
        tool = rpc("tools/call", call)["result"]
        assert tool["isError"] is False
        assert tool["structuredContent"] == http
        assert http["run_id"] == identity
        if identity == run_id:
            assert http["context"]["retrieval"]["version_id"]
            assert http["recalls"]["searches"]
        else:
            assert http["context"] is None and http["result"] is None
        for token in (None, INGEST_TOKEN, EXECUTION_TOKEN, "invalid"):
            request(path, 401, token=token)
            rpc("tools/call", call, token=token, status=401)

    for source, identity in (
        (SOURCE_ID, run_id),
        ("unregistered-source", run_id),
        (EXECUTION_SOURCE, str(uuid.uuid4())),
    ):
        request(f"runs/{source}/{identity}", 404, token=READ_TOKEN)
        result = rpc("tools/call", inspect_run(source, identity))["result"]
        assert result["isError"] is True
        assert result["structuredContent"] == {"error": "not_found"}

    for arguments in (
        {"run_id": run_id},
        {"source_id": EXECUTION_SOURCE, "run_id": 42},
        {
            "source_id": EXECUTION_SOURCE,
            "run_id": run_id,
            "session_id": "other",
        },
    ):
        result = rpc(
            "tools/call", {"name": "inspect_run", "arguments": arguments}
        )
        assert "error" in result or result["result"]["isError"] is True


def verify_history() -> None:
    """Verify discovery, observed data, denial paths, and read-only behavior."""
    write = json.loads(FIXTURE.read_text())["events"][0]
    basic_id = captured_version(write["event_id"])
    history = request("memories", token=READ_TOKEN)
    assert any(
        row["native_id"] == write["payload"]["native_id"]
        and "east" in row["text"]
        for row in history
    )
    events = request("events", token=READ_TOKEN)
    initialize = {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "memscope-integration", "version": "1"},
    }
    for token in (None, INGEST_TOKEN, "invalid"):
        rpc("initialize", initialize, token=token, status=401)
        rpc("tools/list", token=token, status=401)
        rpc("tools/call", inspect_request(basic_id), token=token, status=401)
        rpc("tools/call", search_request("west"), token=token, status=401)
        request(f"memory-versions/{basic_id}", 401, token=token)
    for headers in (
        {"Origin": "https://external.invalid"},
        {"Host": "external.invalid"},
    ):
        rpc(
            "tools/call",
            inspect_request(basic_id),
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
    assert set(tools) == {
        "inspect_memory",
        "inspect_run",
        "list_memory_history",
        "list_sources",
        "read_content",
        "search_memories",
    }
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools.values())
    assert tools["inspect_memory"]["inputSchema"]["required"] == ["version_id"]
    assert tools["list_memory_history"]["inputSchema"]["required"] == [
        "version_id"
    ]
    assert tools["inspect_run"]["inputSchema"]["required"] == [
        "source_id",
        "run_id",
    ]
    assert tools["inspect_run"]["inputSchema"]["additionalProperties"] is False
    assert tools["search_memories"]["inputSchema"]["required"] == ["query"]
    registered = request("sources", token=READ_TOKEN)
    assert registered == {
        "backend_source_id": SOURCE_ID,
        "execution_source_id": EXECUTION_SOURCE,
        "backend_profile": None,
    }
    assert (
        rpc("tools/call", {"name": "list_sources", "arguments": {}})["result"][
            "structuredContent"
        ]
        == registered
    )
    request("sources", 401, token=INGEST_TOKEN)

    observed = request(f"memory-versions/{basic_id}", token=READ_TOKEN)
    assert observed["captured_by"] == write["event_id"]
    assert observed["version_id"] != observed["captured_by"]
    assert observed["text"] == write["payload"]["text"]
    assert observed["native_times"] == write["payload"]["native_times"]

    history_path = f"memory-versions/{basic_id}/history/page"
    first_history = request(f"{history_path}?limit=1", token=READ_TOKEN)
    assert first_history["next_cursor"]
    history_call = history_request(basic_id, limit=1)
    result = rpc("tools/call", history_call)["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == first_history
    assert json.loads(result["content"][0]["text"]) == first_history
    older_history = request(
        f"{history_path}?after={first_history['next_cursor']}", token=READ_TOKEN
    )
    assert older_history["through"] == first_history["through"]
    assert (
        rpc(
            "tools/call",
            history_request(basic_id, after=first_history["next_cursor"]),
        )["result"]["structuredContent"]
        == older_history
    )
    for token in (None, INGEST_TOKEN, EXECUTION_TOKEN, "invalid"):
        request(history_path, 401, token=token)
        rpc("tools/call", history_call, token=token, status=401)
    for limit in (0, 101):
        result = rpc("tools/call", history_request(basic_id, limit=limit))[
            "result"
        ]
        assert result["isError"] is True
        assert result["structuredContent"] == {"error": "invalid_page_size"}
    result = rpc("tools/call", history_request(basic_id, after="invalid"))[
        "result"
    ]
    assert result["isError"] is True
    assert result["structuredContent"] == {"error": "invalid_cursor"}

    search_path = "memories/search"
    matches = request(search_path, body={"query": "WEST"}, token=READ_TOKEN)
    assert matches["truncated"] is False
    assert any(row["version_id"] == basic_id for row in matches["versions"])
    assert all("west" in row["text"].lower() for row in matches["versions"])
    result = rpc("tools/call", search_request("WEST"))["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == matches
    assert json.loads(result["content"][0]["text"]) == matches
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
        response = rpc(
            "tools/call", {"name": "search_memories", "arguments": invalid}
        )
        assert (
            response.get("error", {}).get("code") == -32602
            or response["result"]["isError"]
        )

    for query in ("", "x" * 129, "\0"):
        assert request(
            search_path, 400, body={"query": query}, token=READ_TOKEN
        ) == {"error": "invalid_search_query"}
        result = rpc("tools/call", search_request(query))["result"]
        assert result["isError"] is True
        assert result["structuredContent"] == {"error": "invalid_search_query"}

    for _ in range(2):
        result = rpc(
            "tools/call",
            inspect_request(basic_id),
            extra_headers={"Origin": BASE_URL},
        )["result"]
        assert result["isError"] is False
        assert result["structuredContent"] == observed
        assert json.loads(result["content"][0]["text"]) == observed

    missing = str(uuid.uuid4())
    request(f"memory-versions/{missing}", 404, token=READ_TOKEN)
    request(f"memory-versions/{missing}/history/page", 404, token=READ_TOKEN)
    result = rpc("tools/call", inspect_request(missing))["result"]
    assert result["isError"] is True
    assert result["structuredContent"] == {"error": "not_found"}
    result = rpc("tools/call", history_request(missing))["result"]
    assert result["isError"] is True
    assert result["structuredContent"] == {"error": "not_found"}

    for arguments in (
        {},
        {"version_id": 42},
        {"version_id": basic_id, "source_id": "other-source"},
    ):
        result = rpc(
            "tools/call", {"name": "inspect_memory", "arguments": arguments}
        )
        assert "error" in result or result["result"]["isError"] is True
    result = rpc(
        "tools/call", {"name": "append", "arguments": {"version_id": basic_id}}
    )
    assert "error" in result or result["result"]["isError"] is True
    rpc("tools/call", inspect_request("x" * 16_384), status=413)

    verify_run_queries()
    assert request("events", token=READ_TOKEN) == events
    assert request("memories", token=READ_TOKEN) == history
    print(
        "MCP smoke passed: version, history, and Run parity, denied access, and read-only behavior."
    )


if __name__ == "__main__":
    verify_history()
