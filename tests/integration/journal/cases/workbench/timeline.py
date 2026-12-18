"""Verify Timeline pages against committed events and independently known positions."""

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
    SOURCE_ID,
    WireObject,
    captured_version,
    recall_for,
    request,
    submit,
)


def page(
    *, status: int = 200, token: str | None = READ_TOKEN, **params: str | int
) -> Any:
    """Read one page of the authorized Journal history."""
    return request(f"events?{urlencode(params)}", status, token=token)


def event_ids(result: WireObject) -> list[str]:
    """Return observation identities in Timeline order."""
    return [event["observation"]["event_id"] for event in result["events"]]


def fixed_history() -> tuple[str, WireObject, WireObject, WireObject]:
    """Check later writes, late recall bindings, filter scopes, and empty pages."""
    assert page() == {"events": [], "through": "0", "next_cursor": None}
    page(status=401, token=None)
    page(status=401, token=INGEST_TOKEN)

    write, recall = json.loads(FIXTURE.read_text())["events"]
    isolated_return = {
        **recall,
        "event_id": str(uuid.uuid4()),
        "operation_id": str(uuid.uuid4()),
        "run_id": None,
        "payload": {**recall["payload"], "hits": []},
    }
    recall["payload"]["hits"].append(
        copy.deepcopy(recall["payload"]["hits"][0])
    )
    context, result, *_ = json.loads(
        FIXTURE.with_name("run-observations.json").read_text()
    )["events"]
    assert [r["position"] for r in submit([isolated_return, recall])] == [
        "1",
        "2",
    ]
    assert [
        r["position"] for r in submit([context, result], EXECUTION_TOKEN)
    ] == [
        "3",
        "4",
    ]

    first = page(limit=2, include_runs="true")
    assert first["through"] == "4"
    assert event_ids(first) == [result["event_id"], context["event_id"]]
    cursor = first["next_cursor"]
    assert cursor
    before_write = page(after=cursor, include_runs="true")
    assert before_write["through"] == "4"
    assert before_write["next_cursor"] is None
    assert event_ids(before_write) == [
        recall["event_id"],
        isolated_return["event_id"],
    ]
    assert before_write["events"][0]["recall_versions"] == [None, None, None]

    assert [r["position"] for r in submit([write, recall])] == ["5", "2"]
    version_id = captured_version(write["event_id"])
    assert page(after=cursor, include_runs="true") == before_write
    refreshed = page(limit=5, include_runs="true")
    assert refreshed["through"] == "5"
    assert refreshed["next_cursor"] is None
    assert event_ids(refreshed) == [
        write["event_id"],
        result["event_id"],
        context["event_id"],
        recall["event_id"],
        isolated_return["event_id"],
    ]
    assert refreshed["events"][3]["recall_versions"] == [
        version_id,
        None,
        version_id,
    ]

    filtered_page = page(limit=3)
    assert filtered_page["next_cursor"] is None
    assert event_ids(filtered_page) == [
        write["event_id"],
        recall["event_id"],
        isolated_return["event_id"],
    ]
    assert page() == filtered_page
    assert request(
        f"events/{SOURCE_ID}/{recall['event_id']}", token=READ_TOKEN
    )["recall_versions"] == [version_id, None, version_id]

    assert page(status=400, after=cursor)["error"] == "invalid_cursor"
    assert (
        page(status=400, after=cursor, limit=1, include_runs="true")["error"]
        == "invalid_cursor"
    )
    tampered = ("A" if cursor[0] != "A" else "B") + cursor[1:]
    for bad in ("", "bad+", tampered, "A" * 1024):
        assert (
            page(status=400, after=bad, include_runs="true")["error"]
            == "invalid_cursor"
        )
    for limit in (0, 101, 256, -1, "two"):
        page(status=400, limit=limit, include_runs="true")
    assert (
        request("events?limit=1&limit=2", 400, token=READ_TOKEN)["error"]
        == "invalid_page_query"
    )
    assert (
        page(status=400, include_runs="unknown")["error"]
        == "invalid_page_query"
    )
    page(status=401, token=INGEST_TOKEN, after=cursor, include_runs="true")
    return version_id, context, recall, isolated_return


def bounded_walk(
    version_id: str,
    context: WireObject,
    recall: WireObject,
    isolated_return: WireObject,
) -> None:
    """Traverse more than 100 rows and isolate cursor query shapes."""
    other_context = copy.deepcopy(context)
    other_context["event_id"] = str(uuid.uuid4())
    other_context["run_id"] = str(uuid.uuid4())
    other_context["payload"]["invocation_id"] = str(uuid.uuid4())
    submit([recall_for(other_context, recall)])
    submit([other_context], EXECUTION_TOKEN)
    uses_path = f"memory-versions/{version_id}/uses"
    uses_cursor = request(f"{uses_path}?limit=1", token=READ_TOKEN)[
        "next_cursor"
    ]
    assert uses_cursor
    assert (
        page(status=400, after=uses_cursor, include_runs="true")["error"]
        == "invalid_cursor"
    )

    observed = {}
    filler = [
        {**isolated_return, "event_id": str(uuid.uuid4())} for _ in range(101)
    ]
    for index in range(0, len(filler), 25):
        for receipt in submit(filler[index : index + 25]):
            observed[receipt["event_id"]] = int(receipt["position"])

    initial = page(limit=100, include_runs="true")
    cursor = initial["next_cursor"]
    assert cursor
    assert (
        request(
            f"{uses_path}?{urlencode({'after': cursor})}", 400, token=READ_TOKEN
        )["error"]
        == "invalid_cursor"
    )
    newest = sorted(observed, key=observed.__getitem__, reverse=True)
    assert event_ids(initial) == newest[:100]
    older = page(after=cursor, include_runs="true")
    assert older["through"] == initial["through"]
    assert older["next_cursor"] is None
    assert event_ids(older)[0] == newest[100]
    combined = initial["events"] + older["events"]
    assert (
        len(combined)
        == len({e["observation"]["event_id"] for e in combined})
        == 108
    )
    assert [int(e["position"]) for e in combined] == list(range(108, 0, -1))
    assert len(page(include_runs="true")["events"]) == 20

    filtered = page(limit=2)
    assert filtered["next_cursor"]
    assert (
        page(status=400, after=filtered["next_cursor"], include_runs="true")[
            "error"
        ]
        == "invalid_cursor"
    )
    version = request(f"memory-versions/{version_id}", token=READ_TOKEN)
    assert all(
        event.get("observed_version_id") != version_id
        for event in page(limit=100)["events"]
    )
    _, deletion = json.loads(
        FIXTURE.with_name("deletion-observations.json").read_text()
    )["events"]
    deletion["payload"]["native_id"] = version["native_id"]
    submit([deletion])
    assert page(limit=1)["events"][0]["deletion_history"] == {
        "versions": [{"version_id": version_id, "text": version["text"]}],
        "truncated": False,
    }
    print(
        "Timeline paging passed: 108 events, fixed boundaries, late links, scope binding, stable order, authorization, and deletion history outside the recent page."
    )


if __name__ == "__main__":
    bounded_walk(*fixed_history())
