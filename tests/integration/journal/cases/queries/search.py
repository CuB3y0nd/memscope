"""Verify bounded literal memory searches against an isolated Journal."""

import copy
import json
import uuid
from urllib.parse import urlencode

from transport.http import FIXTURE, READ_TOKEN, WireObject, request, submit


def search(query: str) -> WireObject:
    """Read one authorized search through the public HTTP boundary."""
    result: WireObject = request(
        f"memories/search?{urlencode({'query': query})}", token=READ_TOKEN
    )
    return result


def search_boundaries() -> None:
    """Check result order, the 100-row bound, and literal matching."""
    template = json.loads(FIXTURE.read_text(encoding="utf-8"))["events"][0]
    writes = []
    for index in range(101):
        event = copy.deepcopy(template)
        event["event_id"] = str(uuid.uuid4())
        event["payload"]["native_id"] = f"search-boundary-{index}"
        event["payload"]["text"] = f"Boundary marker {index:03d}"
        writes.append(event)
    for start in range(0, len(writes), 32):
        submit(writes[start : start + 32])

    result = search("MARKER")
    assert result["truncated"] is True
    assert len(result["versions"]) == 100
    assert [row["captured_by"] for row in result["versions"]] == [
        event["event_id"] for event in reversed(writes[1:])
    ]
    assert result["versions"][0]["text"] == "Boundary marker 100"
    assert result["versions"][-1]["text"] == "Boundary marker 001"
    assert search("marker%") == {"versions": [], "truncated": False}
    print(
        "Memory search passed: literal matching, stable order, and 100-row limit."
    )


if __name__ == "__main__":
    search_boundaries()
