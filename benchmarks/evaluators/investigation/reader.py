"""Local MCP reader for a single, preselected development evidence catalog.

The process receives one projection at startup. No model argument selects a
file, connection, native operation or executable. The offline verifier uses the
same bounded lookup to check the literal response for each recorded tool call.
"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path

MAX_READS = 8
MAX_RESULT_BYTES = 48 * 1024
MAX_TOTAL_BYTES = 128 * 1024
_SEARCH_MATCHES = 12


@dataclass
class Catalog:
    """Records are ordered by source, preserving duplicate message bodies."""

    entries: dict[str, str]
    calls: int = 0
    size: int = 0

    def lookup(self, tool: str, value: str) -> str:
        """Resolve an exact record, its group or a bounded literal search."""
        self.calls += 1
        if self.calls > MAX_READS:
            return "Read limit reached."
        term = value.strip()
        if not term or len(term) > 160:
            return "Expected a short nonempty reference or phrase."
        if tool == "inspect":
            rows = {
                key: text
                for key, text in self.entries.items()
                if key == term or key.startswith(term + "/")
            }
            result = json.dumps(rows, ensure_ascii=False)
        elif tool == "search":
            matches = [
                (key, text)
                for key, text in self.entries.items()
                if key != "trace" and term.casefold() in text.casefold()
            ]
            result = json.dumps(
                {
                    "matches": dict(matches[:_SEARCH_MATCHES]),
                    "total": len(matches),
                },
                ensure_ascii=False,
            )
        else:
            raise ValueError("Unknown evidence tool")
        count = len(result.encode())
        if count > MAX_RESULT_BYTES:
            return "Too large. Request individual positions."
        if self.size + count > MAX_TOTAL_BYTES:
            return "Evidence limit reached."
        self.size += count
        return result


def main(path: Path) -> None:
    """Serve fresh read-only tools over the private standard streams."""
    from mcp.server import MCPServer
    from mcp.types import ToolAnnotations

    catalog = Catalog(json.loads(path.read_bytes()))
    app = MCPServer("evidence", log_level="WARNING")
    readonly = ToolAnnotations(
        read_only_hint=True, open_world_hint=False, destructive_hint=False
    )

    @app.tool(annotations=readonly, structured_output=False)
    def inspect(ref: str) -> str:
        """Read trace, a whole source group such as G1 or one turn such as G1/T0."""
        return catalog.lookup("inspect", ref)

    @app.tool(annotations=readonly, structured_output=False)
    def search(query: str) -> str:
        """Find a literal phrase in original inputs, ignoring case. First 12 and count."""
        return catalog.lookup("search", query)

    app.run()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
