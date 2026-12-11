"""Exercise the mounted MCP transport with shared Journal fixture credentials."""

import json
import urllib.error
import urllib.request

from transport.http import BASE_URL, OPENER, READ_TOKEN, WireObject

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
