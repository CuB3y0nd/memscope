"""Bind one LangChain tool to the isolated Bash Worker."""

import json
from pathlib import Path
from threading import Lock

from langchain.tools import ToolRuntime, tool
from langchain_core.tools import BaseTool

from replay.tools.sandbox import ToolResult, execute, receipt


def bash_tool(worker: Path, results: dict[str, ToolResult]) -> BaseTool:
    """Create a Bash tool and retain one receipt per dispatched tool call.

    Args:
        worker: Socket for the current Run's isolated Worker.
        results: Receipts keyed by the framework's tool call ID.

    Returns:
        The LangChain tool bound to this Run.
    """
    dispatch = Lock()

    @tool
    def bash(command: str, runtime: ToolRuntime[None]) -> str:
        """Run a Bash command in the isolated workspace and return its outcome."""
        call_id = runtime.tool_call_id
        if not call_id:
            return json.dumps(
                receipt("rejected", stderr="Missing tool execution scope.")
            )
        with dispatch:
            if call_id not in results:
                try:
                    outcome = json.loads(execute(worker, command))
                except ValueError:
                    outcome = receipt(
                        "unavailable", stderr="Invalid Worker receipt."
                    )
                results[call_id] = {
                    "call_id": call_id,
                    "content": json.dumps(
                        {"call_id": call_id, "receipt": outcome}
                    ),
                }
            return results[call_id]["content"]

    return bash
