"""Expose exact recorded evidence over a private Journal relay socket."""

import json
import socketserver
from collections.abc import Sequence

from transport.http import WireObject
from transport.mcp import PROTOCOL_VERSION, rpc

MAX_FRAME = 16 * 1024


def reply(
    message: WireObject, allowed: Sequence[WireObject]
) -> WireObject | None:
    """Forward MCP discovery and exactly the admitted tool calls.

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
            tool_names = {call["name"] for call in allowed}
            result["result"]["tools"] = [
                tool
                for tool in result["result"]["tools"]
                if tool["name"] in tool_names
            ]
            return result
        if method == "tools/call" and set(params) <= {
            "name",
            "arguments",
            "_meta",
        }:
            # Forward only the authorized tool. App Server's client adds
            # per-Thread progress metadata that the Journal does not need.
            call = {
                "name": params.get("name"),
                "arguments": params.get("arguments"),
            }
            if call in allowed:
                result = rpc(method, call)
                result["id"] = ident
                return result
    return {
        "jsonrpc": "2.0",
        "id": ident,
        "error": {
            "code": -32601,
            "message": "Outside the scoped evidence grant",
        },
    }


class JournalBridge(socketserver.StreamRequestHandler):
    """Relay bounded newline-delimited frames on the private socket."""

    def handle(self) -> None:
        """Close incomplete, oversized, or idle streams without forwarding them."""
        if not isinstance(self.server, EvidenceBridge):
            raise RuntimeError("Journal relay is missing its evidence grant")
        self.request.settimeout(10)
        try:
            while frame := self.rfile.readline(MAX_FRAME + 1):
                if len(frame) > MAX_FRAME or not frame.endswith(b"\n"):
                    return
                message = json.loads(frame)
                if not isinstance(message, dict):
                    return
                response = reply(message, self.server.allowed)
                if response is not None:
                    self.wfile.write(json.dumps(response).encode() + b"\n")
        except ValueError, ConnectionError, TimeoutError:
            return


class EvidenceBridge(socketserver.UnixStreamServer):
    """Serve admitted evidence queries on a disposable Unix socket."""

    def __init__(self, address: str, allowed: Sequence[WireObject]) -> None:
        """Bind the exact tool arguments for the lifetime of this relay."""
        self.allowed = tuple(allowed)
        super().__init__(address, JournalBridge)
