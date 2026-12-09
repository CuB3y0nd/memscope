"""Expose an exact recorded context over a private offline test socket."""

import json
import socketserver
from dataclasses import dataclass
from typing import cast

from transport.http import WireObject

from cases.queries.mcp import PROTOCOL_VERSION, rpc

MAX_FRAME = 16 * 1024
TRACE_TOOL = "trace_memory_sources"


@dataclass(frozen=True)
class TraceGrant:
    """The only context observation the offline Analyst may inspect."""

    source_id: str
    event_id: str

    def arguments(self) -> dict[str, str]:
        """Return the exact argument set permitted by this test grant."""
        return {"source_id": self.source_id, "event_id": self.event_id}


def reply(message: WireObject, grant: TraceGrant) -> WireObject | None:
    """Forward discovery and a single preselected context to the Journal.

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
                if tool["name"] == TRACE_TOOL
            ]
            return result
        if (
            method == "tools/call"
            and params.get("name") == TRACE_TOOL
            and params.get("arguments") == grant.arguments()
            and set(params) <= {"name", "arguments", "_meta"}
        ):
            # Forward only the authorized tool. App Server's client adds
            # per-Thread progress metadata that the Journal does not need.
            result = rpc(
                method, {"name": TRACE_TOOL, "arguments": grant.arguments()}
            )
            result["id"] = ident
            return result
    return {
        "jsonrpc": "2.0",
        "id": ident,
        "error": {
            "code": -32601,
            "message": "Outside the recorded context grant",
        },
    }


class JournalBridge(socketserver.StreamRequestHandler):
    """Relay bounded newline-delimited frames on the private socket."""

    def handle(self) -> None:
        """Close incomplete, oversized, or idle streams without forwarding them."""
        relay = cast(JournalSocket, self.server)
        self.request.settimeout(relay.idle_timeout)
        try:
            while frame := self.rfile.readline(MAX_FRAME + 1):
                if len(frame) > MAX_FRAME or not frame.endswith(b"\n"):
                    return
                message = json.loads(frame)
                if not isinstance(message, dict):
                    return
                response = reply(
                    message, cast(JournalSocket, self.server).grant
                )
                if response is not None:
                    self.wfile.write(json.dumps(response).encode() + b"\n")
        except ValueError, ConnectionError, TimeoutError:
            return


class JournalSocket(socketserver.UnixStreamServer):
    """A private test relay bound to a single authorized context."""

    def __init__(
        self, endpoint: str, grant: TraceGrant, idle_timeout: float
    ) -> None:
        """Bind the socket with the host-selected grant and idle deadline."""
        self.grant = grant
        self.idle_timeout = idle_timeout
        super().__init__(endpoint, JournalBridge)
