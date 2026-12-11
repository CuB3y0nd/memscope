"""Exercise fixed-boundary observed-version history through HTTP."""

import copy
import json
import uuid
from typing import Any
from urllib.parse import urlencode

from transport.http import (
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    WireObject,
    captured_version,
    request,
    submit,
)


def history_path(version_id: str) -> str:
    """Address the observed history selected by an exact version."""
    return f"memory-versions/{version_id}/history/page"


def page(
    path: str,
    *,
    after: str | None = None,
    limit: int | str | None = None,
    status: int = 200,
    token: str | None = READ_TOKEN,
) -> Any:
    """Read one history page with independently selected arguments."""
    query = urlencode(
        {
            key: value
            for key, value in (("after", after), ("limit", limit))
            if value is not None
        }
    )
    return request(f"{path}?{query}", status, token=token)


def version_ids(result: WireObject) -> list[str]:
    """Return immutable IDs in the response's Journal receipt order."""
    return [item["version_id"] for item in result["versions"]]


def fixed_history() -> None:
    """Check stable pages, duplicate text, cursor isolation, and bounded walks."""
    write = copy.deepcopy(json.loads(FIXTURE.read_text())["events"][0])
    first_write = {**write, "event_id": str(uuid.uuid4())}
    same_text = {**write, "event_id": str(uuid.uuid4())}
    other_write = copy.deepcopy(write)
    other_write["event_id"] = str(uuid.uuid4())
    other_write["payload"]["native_id"] = "another-record"
    submit([first_write, same_text, other_write])
    first_id = captured_version(first_write["event_id"])
    same_id = captured_version(same_text["event_id"])
    other_id = captured_version(other_write["event_id"])
    target = history_path(first_id)

    initial = page(target, limit=1)
    assert version_ids(initial) == [same_id]
    assert initial["versions"][0]["text"] == first_write["payload"]["text"]
    assert (
        initial["versions"][0]["native_times"]
        == write["payload"]["native_times"]
    )
    continuation = initial["next_cursor"]
    assert continuation

    later_write = copy.deepcopy(write)
    later_write["event_id"] = str(uuid.uuid4())
    later_write["payload"]["text"] = "A later observation."
    later_write["payload"]["native_times"]["updated_at"] = (
        "2026-03-10T19:00:00.123456+00:00"
    )
    submit([later_write])
    later_id = captured_version(later_write["event_id"])

    last = page(target, after=continuation)
    assert version_ids(last) == [first_id]
    assert last["through"] == initial["through"]
    assert last["next_cursor"] is None
    assert page(history_path(same_id), after=continuation) == last
    page(history_path(later_id), after=continuation, status=404)
    refreshed = page(target, limit=10)
    assert version_ids(refreshed) == [later_id, same_id, first_id]
    assert int(refreshed["through"]) > int(initial["through"])
    assert refreshed["next_cursor"] is None
    assert refreshed["versions"][0]["captured_by"] == later_write["event_id"]
    assert refreshed["versions"][0]["native_times"]["updated_at"]
    assert len({row["version_id"] for row in refreshed["versions"]}) == 3
    assert [row["text"] for row in refreshed["versions"][1:]] == [
        first_write["payload"]["text"],
        first_write["payload"]["text"],
    ]

    empty_other = page(history_path(other_id))
    assert version_ids(empty_other) == [other_id]
    assert empty_other["next_cursor"] is None
    assert page(history_path(other_id), after=continuation, status=400) == {
        "error": "invalid_cursor"
    }
    tampered = ("A" if continuation[0] != "A" else "B") + continuation[1:]
    for invalid in ("", "invalid+", "A" * 2048, tampered):
        assert (
            page(target, after=invalid, status=400)["error"] == "invalid_cursor"
        )
    assert page(target, after=continuation, limit=2, status=400)["error"] == (
        "invalid_cursor"
    )
    for limit in (0, 101, 256, -1, "two"):
        page(target, limit=limit, status=400)
    assert request(f"{target}?limit=1&limit=2", 400, token=READ_TOKEN) == {
        "error": "invalid_page_query"
    }
    missing = history_path(str(uuid.uuid4()))
    page(missing, status=404)
    for token in (None, INGEST_TOKEN, EXECUTION_TOKEN, "invalid"):
        page(target, status=401, token=token)
        page(target, after=tampered, status=401, token=INGEST_TOKEN)

    filler = []
    for _ in range(100):
        event = copy.deepcopy(write)
        event["event_id"] = str(uuid.uuid4())
        filler.append(event)
    for start in range(0, len(filler), 25):
        submit(filler[start : start + 25])
    assert len(page(target)["versions"]) == 20
    full_first = page(target, limit=100)
    assert len(full_first["versions"]) == 100
    assert len(set(version_ids(full_first))) == 100
    remainder = page(target, after=full_first["next_cursor"])
    assert version_ids(remainder) == [later_id, same_id, first_id]
    assert remainder["through"] == full_first["through"]
    assert remainder["next_cursor"] is None
    print(
        "Memory history passed: fixed boundaries, identical text, late arrivals, "
        "103 versions, cursor scope, limits, and authorization."
    )


if __name__ == "__main__":
    fixed_history()
