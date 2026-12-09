"""Verify bounded literal and similar-text searches against an isolated Journal."""

import copy
import json
import uuid

from transport.http import FIXTURE, READ_TOKEN, WireObject, request, submit


def search(query: str, *, similar: bool = False) -> WireObject:
    """Read one authorized search through the public HTTP boundary."""
    result: WireObject = request(
        "memories/search/similar" if similar else "memories/search",
        body={"query": query},
        token=READ_TOKEN,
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
    assert search("BOUNDARY MARKER", similar=True) == result
    assert search("marker%") == {"versions": [], "truncated": False}
    terms = "Straße ς (literal!%_\\marker)  " + "🚀" * 65
    original = copy.deepcopy(template)
    original["event_id"] = str(uuid.uuid4())
    original["payload"]["native_id"] = "unicode-search-version"
    original["payload"]["text"] = terms
    submit([original])
    for query in ("STRASSE", "Σ", "literal!%_\\marker", "  🚀", "🚀" * 65):
        matches = search(query)["versions"]
        assert [row["captured_by"] for row in matches] == [original["event_id"]]
        assert matches[0]["text"] == terms
    assert search("  Straße")["versions"] == []
    preferred = copy.deepcopy(template)
    preferred["event_id"] = str(uuid.uuid4())
    preferred["payload"]["native_id"] = "similar-search-version"
    preferred["payload"]["text"] = "The boundary markker applies to this entry."
    submit([preferred])
    assert search("BOUNDARY MARKER", similar=True) == result
    assert (
        search("BOUNDARY MARKKER")["versions"][0]["captured_by"]
        == preferred["event_id"]
    )
    similar = search("BOUNDARY MARKKER", similar=True)
    assert similar["truncated"] is True
    assert similar["versions"][0]["captured_by"] == preferred["event_id"]
    assert similar["versions"][1:] == result["versions"][:-1]
    assert search("🚀%_", similar=True) == {"versions": [], "truncated": False}
    print(
        "Memory search passed: literal Unicode matching, similarity ranking, "
        "stable ties, and the 100-row limit."
    )


if __name__ == "__main__":
    search_boundaries()
