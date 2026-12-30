"""Exercise the mounted MCP transport with shared Journal fixture credentials."""

import json
import urllib.error
import urllib.request
from urllib.parse import urlencode

from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    OPENER,
    READ_TOKEN,
    WireObject,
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


def finding_request(finding_id: str, revision: str) -> WireObject:
    """Build an exact Finding lookup for the shared MCP transport."""
    return {
        "name": "get_finding",
        "arguments": {"id": finding_id, "revision": revision},
    }


def memory_uses_request(
    reference: WireObject,
    limit: int | str | None = None,
    after: str | None = None,
) -> WireObject:
    """Build a typed page request for an exact memory version's recorded uses."""
    arguments: WireObject = {"reference": reference}
    if limit is not None:
        arguments["limit"] = limit
    if after is not None:
        arguments["after"] = after
    return {"name": "list_memory_uses", "arguments": arguments}


def read_run(
    run_id: str, through: str | None = None
) -> tuple[WireObject, WireObject]:
    """Read the task and its MCP metadata through the same authorized cut."""
    path = f"runs/{EXECUTION_SOURCE}/{run_id}"
    reference: WireObject = {"kind": "run", "run_id": run_id}
    if through is not None:
        path += f"?{urlencode({'through': through})}"
        reference["through"] = through
    http: WireObject = request(path, token=READ_TOKEN)
    tool = rpc("tools/call", inspect_request(reference))["result"]
    assert tool["isError"] is False
    mcp: WireObject = tool["structuredContent"]
    assert mcp["coverage"] == http["coverage"]
    return http, mcp
