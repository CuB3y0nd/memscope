"""Expose source discovery over a local socket with a disposable Journal grant."""

import json
import socketserver

from transport.http import WireObject

from cases.queries.mcp import PROTOCOL_VERSION, rpc

MAX_FRAME = 16 * 1024


def reply(message: WireObject) -> WireObject | None:
    """Forward MCP discovery and the argument-free source tool to the Journal.

    The upstream endpoint and local read grant come from the test process. The
    Analyst cannot select a destination, supply headers, or read the grant.
    """
    method = message.get("method")
    params = message.get("params", {})
    ident = message.get("id")
    if message.get("jsonrpc") == "2.0" and isinstance(params, dict):
        if method == "initialize":
            version = params.get("protocolVersion")
            if version in ("2025-06-18", PROTOCOL_VERSION):
                result = rpc(
                    method,
                    params,
                    extra_headers={"MCP-Protocol-Version": version},
                )
                result["id"] = ident
                return result
        if method == "notifications/initialized" and ident is None:
            rpc(method, params, status=202, notification=True)
            return None
        if method == "tools/list":
            result = rpc(method, params)
            result["id"] = ident
            result["result"]["tools"] = [
                tool
                for tool in result["result"]["tools"]
                if tool["name"] == "list_sources"
            ]
            return result
        if (
            method == "tools/call"
            and params.get("name") == "list_sources"
            and params.get("arguments", {}) == {}
            and set(params) <= {"name", "arguments", "_meta"}
        ):
            # Forward only the authorized tool. App Server's client adds
            # per-Thread progress metadata that the Journal does not need.
            result = rpc(method, {"name": "list_sources", "arguments": {}})
            result["id"] = ident
            return result
    return {
        "jsonrpc": "2.0",
        "id": ident,
        "error": {
            "code": -32601,
            "message": "Outside the source discovery grant",
        },
    }


class JournalBridge(socketserver.StreamRequestHandler):
    """Relay bounded newline-delimited frames on the private socket."""

    def handle(self) -> None:
        """Close incomplete, oversized, or idle streams without forwarding them."""
        self.request.settimeout(10)
        try:
            while frame := self.rfile.readline(MAX_FRAME + 1):
                if len(frame) > MAX_FRAME or not frame.endswith(b"\n"):
                    return
                message = json.loads(frame)
                if not isinstance(message, dict):
                    return
                response = reply(message)
                if response is not None:
                    self.wfile.write(json.dumps(response).encode() + b"\n")
        except ValueError, ConnectionError, TimeoutError:
            return
