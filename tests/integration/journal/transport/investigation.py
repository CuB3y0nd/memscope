"""Speak JSON-RPC to the real local MCP launcher using a test Journal."""

import json
import os
import subprocess
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from select import select
from typing import IO, Any

from transport.http import WireObject


class Peer:
    """Speak to the trusted launcher without sending credentials in tool calls."""

    def __init__(self, reader: IO[str], writer: IO[str]) -> None:
        """Use the isolated launcher’s response and request streams."""
        self.reader = reader
        self.writer = writer
        self.sequence = 0

    def send(
        self, method: str, params: WireObject, *, notify: bool = False
    ) -> Any:
        """Match one response by request ID with a bounded wait."""
        frame: WireObject = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
        }
        if not notify:
            self.sequence += 1
            frame["id"] = self.sequence
        self.writer.write(json.dumps(frame) + "\n")
        self.writer.flush()
        if notify:
            return None
        assert select([self.reader], [], [], 8)[0], method
        response = json.loads(self.reader.readline())
        assert response["id"] == self.sequence, response
        return response

    def call(
        self, name: str, args: WireObject | None = None, *, error: str = ""
    ) -> Any:
        """Distinguish schema denial from a controlled Core refusal."""
        reply = self.send("tools/call", {"name": name, "arguments": args or {}})
        if error == "invalid_parameters":
            assert reply["result"]["isError"], reply
            assert "structuredContent" not in reply["result"], reply
            return None
        result = reply["result"]
        assert "structuredContent" in result, result
        data = result["structuredContent"]
        if error:
            assert result["isError"] and data == {"error": error}, result
        else:
            assert not result.get("isError"), result
        return data


def launcher(finding: WireObject) -> list[str]:
    """Bind the trusted launcher to exactly one prepared revision."""
    return [
        os.environ["MEMSCOPE_CLI"],
        "analyst",
        "evidence",
        "--finding",
        finding["id"],
        "--revision",
        finding["revision"],
    ]


@contextmanager
def investigation(finding: WireObject) -> Iterator[Peer]:
    """Open one prepared scope and remove the launcher even on failed assertions."""
    with subprocess.Popen(
        launcher(finding),
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        assert child.stdout and child.stdin
        try:
            peer = Peer(child.stdout, child.stdin)
            reply = peer.send(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "journal-test", "version": "0.0.1"},
                },
            )
            assert "tools" in reply["result"]["capabilities"]
            peer.send("notifications/initialized", {}, notify=True)
            yield peer
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                raise


def offline_thread(probe: str, finding: WireObject) -> WireObject:
    """Attach one private socket to the same MCP server used by direct peers."""
    endpoint = Path.cwd() / "prepared.sock"
    image = subprocess.check_output(
        [
            "docker",
            "image",
            "inspect",
            "--format",
            "{{.Id}}",
            "memscope-local/analyst:codex-0.174.0",
        ],
        text=True,
        timeout=15,
    ).strip()
    reference = json.dumps(
        {"id": finding["id"], "revision": finding["revision"]}
    )
    result = subprocess.check_output(
        [probe, str(endpoint), image, str(uuid.uuid4()), reference], timeout=240
    )
    evidence: WireObject = json.loads(result)
    return evidence
