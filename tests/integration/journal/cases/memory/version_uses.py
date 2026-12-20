"""Exercise fixed historical pages through the authorized HTTP interface."""

import copy
import json
import os
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from transport.http import (
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    WireObject,
    captured_version,
    recall_for,
    request,
    submit,
)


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
    target = f"memory-versions/{version_id}/uses"
    other = f"memory-versions/{second_id}/uses"
    empty = request(other, token=READ_TOKEN)
    assert empty["uses"] == [] and empty["next_cursor"] is None
    request(f"memory-versions/{uuid.uuid4()}/uses", 404, token=READ_TOKEN)
    request(target, 401)
    request(target, 401, token=INGEST_TOKEN)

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
    assert page(after=continuation, limit=2) == last

    current = page(limit=5)
    assert ids(current) == [
        event["event_id"]
        for event in [newer, latest, middle, late_context, old]
    ]
    assert int(current["through"]) > int(first["through"])
    assert current["next_cursor"] is None
    assert len(page(limit=1)["uses"]) == 1
    assert request(other, token=READ_TOKEN)["uses"] == []

    tampered = ("A" if continuation[0] != "A" else "B") + continuation[1:]
    for invalid in ("", "invalid+", "A" * 2048, tampered):
        assert page(after=invalid, status=400)["error"] == "invalid_cursor"
    assert (
        page(after=continuation, limit=1, status=400)["error"]
        == "invalid_cursor"
    )
    assert (
        page(after=continuation, path=other, status=400)["error"]
        == "invalid_cursor"
    )
    page(after=tampered, status=401, token=INGEST_TOKEN)
    for limit in (0, 101, 256, -1, "two"):
        page(limit=limit, status=400)
    assert (
        request(f"{target}?limit=1&limit=2", 400, token=READ_TOKEN)["error"]
        == "invalid_page_query"
    )

    many, recalls = zip(*(task() for _ in range(100)), strict=True)
    for start in range(0, len(many), 25):
        submit(recalls[start : start + 25])
        submit(many[start : start + 25], EXECUTION_TOKEN)
    assert len(page()["uses"]) == 20
    full_first = page(limit=100)
    assert ids(full_first) == [event["event_id"] for event in reversed(many)]
    remainder = page(after=full_first["next_cursor"])
    assert ids(remainder) == ids(current)
    assert remainder["through"] == full_first["through"]
    assert remainder["next_cursor"] is None
    if version_file := os.environ.get("MEMSCOPE_TEST_USES_VERSION_FILE"):
        Path(version_file).write_text(version_id, encoding="utf-8")
    print(
        "Paging smoke passed: fixed snapshots, late binds, repeatable cursors, limits, empty pages, and authorization."
    )


if __name__ == "__main__":
    pages_match_snapshot()
