"""Exercise the same fixed historical pages through HTTP and MCP."""

import copy
import json
import uuid
from typing import Any, cast
from urllib.parse import urlencode

from transport.http import (
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    captured_version,
    recall_for,
    request,
    submit,
)
from transport.mcp import memory_reference, memory_uses_request, rpc


def pages_match_snapshot() -> None:
    """Check page boundaries, later arrivals, isolation, and cursor validation."""
    write, recall = json.loads(FIXTURE.read_text())["events"]
    write["event_id"] = str(uuid.uuid4())
    recall["event_id"] = str(uuid.uuid4())
    recall["operation_id"] = str(uuid.uuid4())
    write["payload"]["native_write"]["position"] = "4"
    recall["payload"]["hits"][0]["native_revision"]["position"] = "4"
    second = copy.deepcopy(write)
    second["event_id"] = str(uuid.uuid4())
    second["payload"]["native_write"]["position"] = "5"
    submit([write, second, recall])
    version_id = captured_version(write["event_id"])
    second_id = captured_version(second["event_id"])
    reference = memory_reference(
        SOURCE_ID, write["payload"]["native_id"], version_id
    )["reference"]
    other_reference = memory_reference(
        SOURCE_ID, second["payload"]["native_id"], second_id
    )["reference"]
    target = f"memory-versions/{version_id}/uses"
    other = f"memory-versions/{second_id}/uses"

    def mcp_page(
        selected: WireObject = reference,
        *,
        after: str | None = None,
        limit: int | str | None = None,
    ) -> WireObject:
        result = rpc(
            "tools/call",
            memory_uses_request(selected, limit=limit, after=after),
        )["result"]
        assert result["isError"] is False and result["content"] == []
        return cast(WireObject, result["structuredContent"])

    def mcp_error(
        selected: WireObject = reference,
        *,
        after: str | None = None,
        limit: int | str | None = None,
    ) -> WireObject:
        result = rpc(
            "tools/call",
            memory_uses_request(selected, limit=limit, after=after),
        )["result"]
        assert result["isError"] is True
        return cast(WireObject, result["structuredContent"])

    empty = request(other, token=READ_TOKEN)
    assert empty["uses"] == [] and empty["next_cursor"] is None
    assert mcp_page(other_reference) == empty
    missing_reference = copy.deepcopy(reference)
    missing_reference["version_id"] = str(uuid.uuid4())
    request(f"memory-versions/{uuid.uuid4()}/uses", 404, token=READ_TOKEN)
    assert mcp_error(missing_reference) == {"error": "not_found"}
    request(target, 401)
    request(target, 401, token=INGEST_TOKEN)
    for token in (None, INGEST_TOKEN, "invalid"):
        rpc(
            "tools/call",
            memory_uses_request(reference),
            token=token,
            status=401,
        )

    inexact = []
    for source, native_id in (
        ("unregistered-source", write["payload"]["native_id"]),
        (SOURCE_ID, "different-native-record"),
    ):
        candidate = copy.deepcopy(reference)
        candidate["key"]["source_id"] = source
        candidate["key"]["native_key"]["id"] = native_id
        inexact.append(candidate)
    with_generation = copy.deepcopy(reference)
    with_generation["key"]["generation"] = "0"
    inexact.append(with_generation)
    for native_key in (
        {"kind": "namespaced", "namespace": ["scope"], "key": "record"},
        {"kind": "composite", "parts": ["scope", "record"]},
    ):
        candidate = copy.deepcopy(reference)
        candidate["key"]["native_key"] = native_key
        inexact.append(candidate)
    for candidate in inexact:
        assert mcp_error(candidate) == {"error": "not_found"}

    template = json.loads(
        FIXTURE.with_name("run-observations.json").read_text()
    )["events"][0]

    def task() -> tuple[WireObject, WireObject]:
        event = copy.deepcopy(template)
        event["event_id"] = str(uuid.uuid4())
        event["run_id"] = str(uuid.uuid4())
        event["payload"]["invocation_id"] = str(uuid.uuid4())
        return event, recall_for(event, recall)

    (old, old_recall), (middle, middle_recall), (latest, latest_recall) = [
        task() for _ in range(3)
    ]
    late_context, late_recall = task()
    # One submission cites two searches of the same revision. Only one
    # search is present at first. Neither historical page may count it twice.
    middle_copy = copy.deepcopy(middle)
    second_origin = recall_for(middle_copy, recall)
    middle["payload"]["memories"][0]["sources"].append(
        middle_copy["payload"]["memories"][0]["sources"][0]
    )
    submit([old_recall, middle_recall, latest_recall])
    submit([old, late_context, middle, latest], EXECUTION_TOKEN)

    def page(
        *,
        after: str | None = None,
        limit: int | str | None = None,
        path: str = target,
        status: int = 200,
        token: str = READ_TOKEN,
    ) -> Any:
        query = urlencode(
            {
                k: v
                for k, v in (("after", after), ("limit", limit))
                if v is not None
            }
        )
        return request(f"{path}?{query}", status, token=token)

    def ids(result: WireObject) -> list[str]:
        return [item["context_event_id"] for item in result["uses"]]

    first = page(limit=2)
    assert ids(first) == [latest["event_id"], middle["event_id"]]
    assert isinstance(first["through"], str) and first["through"].isdigit()
    assert mcp_page(limit=2) == first
    continuation = first["next_cursor"]
    assert continuation

    newer, newer_recall = task()
    submit([newer_recall])
    submit([newer], EXECUTION_TOKEN)
    submit([late_recall, second_origin])
    submit([middle], EXECUTION_TOKEN)

    last = page(after=continuation)
    assert ids(last) == [old["event_id"]]
    assert last["through"] == first["through"]
    assert last["next_cursor"] is None
    assert mcp_page(after=continuation) == last
    assert page(after=continuation, limit=2) == last
    assert mcp_page(after=continuation, limit=2) == last

    current = page(limit=5)
    assert ids(current) == [
        event["event_id"]
        for event in [newer, latest, middle, late_context, old]
    ]
    assert int(current["through"]) > int(first["through"])
    assert current["next_cursor"] is None
    assert mcp_page(limit=5) == current
    assert len(page(limit=1)["uses"]) == 1
    assert len(mcp_page(limit=1)["uses"]) == 1
    assert request(other, token=READ_TOKEN)["uses"] == []
    assert mcp_page(other_reference)["uses"] == []

    tampered = ("A" if continuation[0] != "A" else "B") + continuation[1:]
    for invalid in ("", "invalid+", "A" * 2048, tampered):
        assert page(after=invalid, status=400)["error"] == "invalid_cursor"
        assert mcp_error(after=invalid) == {"error": "invalid_cursor"}
    assert (
        page(after=continuation, limit=1, status=400)["error"]
        == "invalid_cursor"
    )
    assert mcp_error(after=continuation, limit=1) == {"error": "invalid_cursor"}
    assert (
        page(after=continuation, path=other, status=400)["error"]
        == "invalid_cursor"
    )
    assert mcp_error(other_reference, after=continuation) == {
        "error": "invalid_cursor"
    }
    page(after=tampered, status=401, token=INGEST_TOKEN)
    rpc(
        "tools/call",
        memory_uses_request(reference, after=tampered),
        token=INGEST_TOKEN,
        status=401,
    )
    for invalid_size in (0, 101):
        page(limit=invalid_size, status=400)
        assert mcp_error(limit=invalid_size) == {"error": "invalid_page_size"}
    for invalid_limit in (256, -1, "two"):
        page(limit=invalid_limit, status=400)
        rejected = rpc(
            "tools/call", memory_uses_request(reference, limit=invalid_limit)
        )
        assert "error" in rejected or rejected["result"]["isError"] is True
    assert (
        request(f"{target}?limit=1&limit=2", 400, token=READ_TOKEN)["error"]
        == "invalid_page_query"
    )

    many, recalls = zip(*(task() for _ in range(100)), strict=True)
    for start in range(0, len(many), 25):
        submit(recalls[start : start + 25])
        submit(many[start : start + 25], EXECUTION_TOKEN)
    default_page = page()
    assert len(default_page["uses"]) == 20
    assert mcp_page() == default_page
    full_first = page(limit=100)
    assert ids(full_first) == [event["event_id"] for event in reversed(many)]
    assert mcp_page(limit=100) == full_first
    remainder = page(after=full_first["next_cursor"])
    assert ids(remainder) == ids(current)
    assert remainder["through"] == full_first["through"]
    assert remainder["next_cursor"] is None
    assert mcp_page(after=full_first["next_cursor"]) == remainder

    quiescent = request("events?include_runs=true&limit=1", token=READ_TOKEN)
    assert mcp_page(limit=2) == page(limit=2)
    assert (
        request("events?include_runs=true&limit=1", token=READ_TOKEN)
        == quiescent
    )
    print(
        "Paging smoke passed: HTTP/MCP parity, fixed snapshots, late binds, "
        "repeatable cursors, limits, exact references, and authorization."
    )


if __name__ == "__main__":
    pages_match_snapshot()
