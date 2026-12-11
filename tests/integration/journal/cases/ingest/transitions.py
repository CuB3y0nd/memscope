"""Verify credentials, exact history, and late evidence for version transitions."""

import copy
import json
import sys
import uuid
from pathlib import Path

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

from cases.queries.mcp import inspect_request, rpc


def fixture_write(index: int) -> WireObject:
    """Load an immutable example shared with the browser acceptance test."""
    return copy.deepcopy(
        json.loads(FIXTURE.with_name("version-transitions.json").read_text())[
            "events"
        ][index]
    )


def check_denied() -> None:
    """An ordinary registered Backend Adapter cannot submit native position evidence."""
    request("events", 401, token=INGEST_TOKEN, events=[fixture_write(0)])


def check_transitions(registration_path: Path) -> None:
    """Verify late binding and withhold links whose predecessor evidence conflicts."""
    registration = json.loads(registration_path.read_text(encoding="utf-8"))
    assert registration["native_scope"] == "version-collection"
    assert uuid.UUID(registration["scope_lifecycle"]).version == 4

    def qualified_write(index: int) -> WireObject:
        event = fixture_write(index)
        event["payload"]["native_write"].update(registration)
        return event

    before = qualified_write(0)
    after = qualified_write(1)
    request("events", 401, token=EXECUTION_TOKEN, events=[after])
    for field in ("native_scope", "scope_lifecycle"):
        outside = copy.deepcopy(after)
        outside["payload"]["native_write"][field] = str(uuid.uuid4())
        request("events", 401, token=INGEST_TOKEN, events=[outside])

    receipt = submit([after])
    assert submit([after]) == receipt
    duplicate_position = qualified_write(1)
    duplicate_position["event_id"] = str(uuid.uuid4())
    request("events", 409, token=INGEST_TOKEN, events=[duplicate_position])
    version = captured_version(after["event_id"])
    path = f"memory-versions/{version}"
    assert "previous_version_id" not in request(path, token=READ_TOKEN)
    submit([before])
    previous = captured_version(before["event_id"])
    updated = request(path, token=READ_TOKEN)
    assert updated["previous_version_id"] == previous
    history = request(f"{path}/history/page?limit=1", token=READ_TOKEN)
    assert [row["version_id"] for row in history["versions"]] == [previous]
    older_history = request(
        f"{path}/history/page?after={history['next_cursor']}", token=READ_TOKEN
    )
    assert older_history["through"] == history["through"]
    assert [row["version_id"] for row in older_history["versions"]] == [version]
    assert older_history["versions"][0]["previous_version_id"] == previous
    assert older_history["next_cursor"] is None
    assert (
        rpc("tools/call", inspect_request(version))["result"][
            "structuredContent"
        ]
        == updated
    )
    assert (
        request(f"memory-versions/{previous}", token=READ_TOKEN)["text"]
        == before["payload"]["text"]
    )

    for invalid_position in (
        "09007199254740995",
        "18446744073709551616",
        "9007199254740993",
    ):
        invalid = qualified_write(1)
        invalid["event_id"] = str(uuid.uuid4())
        invalid["payload"]["native_write"]["position"] = invalid_position
        request("events", 400, token=INGEST_TOKEN, events=[invalid])
    missing_operation = qualified_write(1)
    missing_operation["event_id"] = str(uuid.uuid4())
    missing_operation.pop("operation_id")
    request("events", 400, token=INGEST_TOKEN, events=[missing_operation])

    for offset, (identity, claimed_text, claimed_position) in enumerate(
        (
            ("different-record", before["payload"]["text"], "9007199254740993"),
            ("version-record", "A different pre-state", "9007199254740993"),
            ("version-record", before["payload"]["text"], "9007199254740992"),
        )
    ):
        with_conflict = qualified_write(1)
        with_conflict["event_id"] = str(uuid.uuid4())
        with_conflict["payload"]["native_id"] = identity
        evidence = with_conflict["payload"]["native_write"]
        evidence["position"] = str(9007199254740996 + offset)
        evidence["previous"].update(
            text=claimed_text, position=claimed_position
        )
        submit([with_conflict])
        distinct = captured_version(with_conflict["event_id"])
        assert "previous_version_id" not in request(
            f"memory-versions/{distinct}", token=READ_TOKEN
        )

    intervening_before, intervening_after = (
        qualified_write(0),
        qualified_write(1),
    )
    for event in (intervening_before, intervening_after):
        event["event_id"] = str(uuid.uuid4())
        event["payload"]["native_id"] = "interleaved-record"
    intervening_after["payload"]["native_write"]["previous"]["event_id"] = (
        intervening_before["event_id"]
    )
    submit([intervening_after, intervening_before])
    interleaved_version = captured_version(intervening_after["event_id"])
    interleaved_previous = captured_version(intervening_before["event_id"])
    interleaved_path = f"memory-versions/{interleaved_version}"
    assert (
        request(interleaved_path, token=READ_TOKEN)["previous_version_id"]
        == interleaved_previous
    )
    interleaved_history = request(
        f"{interleaved_path}/history/page?limit=1", token=READ_TOKEN
    )
    assert [row["version_id"] for row in interleaved_history["versions"]] == [
        interleaved_previous
    ]
    intermediate = copy.deepcopy(intervening_before)
    intermediate["event_id"] = str(uuid.uuid4())
    intermediate["payload"]["native_write"]["position"] = "9007199254740994"
    submit([intermediate])
    assert "previous_version_id" not in request(
        interleaved_path, token=READ_TOKEN
    )

    continued_history = request(
        f"{interleaved_path}/history/page?after={interleaved_history['next_cursor']}",
        token=READ_TOKEN,
    )
    assert continued_history["through"] == interleaved_history["through"]
    assert [row["version_id"] for row in continued_history["versions"]] == [
        interleaved_version
    ]
    assert continued_history["versions"][0]["previous_version_id"] == (
        interleaved_previous
    )
    current_history = request(
        f"{interleaved_path}/history/page?limit=100", token=READ_TOKEN
    )
    current_updated = next(
        row
        for row in current_history["versions"]
        if row["version_id"] == interleaved_version
    )
    assert "previous_version_id" not in current_updated
    print(
        "Version transitions passed: scope grants, exact evidence, retries, late resolution, and intervening writes."
    )


if __name__ == "__main__":
    if sys.argv[1] == "denied":
        check_denied()
    else:
        check_transitions(Path(sys.argv[1]))
