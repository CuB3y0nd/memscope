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
    SOURCE_ID,
    WireObject,
    captured_version,
    request,
    submit,
)
from transport.mcp import inspect_request, memory_reference, rpc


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
    recall = json.loads(FIXTURE.read_text())["events"][1]
    request("events", 401, token=INGEST_TOKEN, events=[recall])


def check_transitions(registration_path: Path) -> None:
    """Verify late binding and withhold links whose predecessor evidence conflicts."""
    registration = json.loads(registration_path.read_text(encoding="utf-8"))
    assert registration["native_scope"] == "version-collection"
    assert uuid.UUID(registration["scope_lifecycle"]).version == 4

    # An approved write scope alone grants no authority over search revisions.
    recall = json.loads(FIXTURE.read_text())["events"][1]
    recall["payload"]["hits"][0]["native_revision"].update(registration)
    request("events", 401, token=INGEST_TOKEN, events=[recall])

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
    original_cut = receipt[0]["position"]
    lineage_path = f"{path}/lineage"
    unlinked = request(lineage_path, token=READ_TOKEN)["versions"]
    assert [node["version_id"] for node in unlinked] == [version]
    assert unlinked[0]["unverified_predecessor"]
    submit([before])
    assert (
        request(f"{lineage_path}?through={original_cut}", token=READ_TOKEN)[
            "versions"
        ]
        == unlinked
    )
    previous = captured_version(before["event_id"])
    updated = request(path, token=READ_TOKEN)
    assert updated["previous_version_id"] == previous
    reference = memory_reference(SOURCE_ID, updated["native_id"], version)
    observed = rpc("tools/call", inspect_request(reference))["result"][
        "structuredContent"
    ]
    assert (
        observed["previous"]
        == memory_reference(SOURCE_ID, updated["native_id"], previous)[
            "reference"
        ]
    )
    assert observed["captured_by"]["event_id"] == updated["captured_by"]
    assert "text" not in observed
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
    for invalid_scope in ("", "é" * 65, "person\0scope"):
        invalid = qualified_write(1)
        invalid["event_id"] = str(uuid.uuid4())
        invalid["payload"]["native_write"]["user_scope"] = invalid_scope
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
    before_intervention = submit([intervening_before, intervening_after])[-1][
        "position"
    ]
    interleaved_path = (
        f"memory-versions/{captured_version(intervening_after['event_id'])}"
    )
    assert request(interleaved_path, token=READ_TOKEN)[
        "previous_version_id"
    ] == captured_version(intervening_before["event_id"])
    intermediate = copy.deepcopy(intervening_before)
    intermediate["event_id"] = str(uuid.uuid4())
    intermediate["payload"]["native_write"]["position"] = "9007199254740994"
    submit([intermediate])
    assert "previous_version_id" not in request(
        interleaved_path, token=READ_TOKEN
    )
    interrupted = request(f"{interleaved_path}/lineage", token=READ_TOKEN)[
        "versions"
    ]
    assert len(interrupted) == 1 and interrupted[0]["unverified_predecessor"]
    historical = request(
        f"{interleaved_path}/lineage?through={before_intervention}",
        token=READ_TOKEN,
    )["versions"]
    assert len(historical) == 2 and not historical[-1]["unverified_predecessor"]
    # A surviving text match cannot reconnect a native ID across deletion.
    deleted_before, reinserted = (qualified_write(0), qualified_write(1))
    for event in (deleted_before, reinserted):
        event["event_id"] = str(uuid.uuid4())
        event["payload"]["native_id"] = "deleted-then-reused"
    reinserted["payload"]["native_write"]["previous"]["event_id"] = (
        deleted_before["event_id"]
    )
    deletion = {
        "event_id": str(uuid.uuid4()),
        "operation_id": str(uuid.uuid4()),
        "payload": {
            "kind": "mutation",
            "change": "delete",
            "native_id": "deleted-then-reused",
        },
    }
    submit([deleted_before, deletion, reinserted])
    reused = captured_version(reinserted["event_id"])
    line = request(f"memory-versions/{reused}/lineage", token=READ_TOKEN)
    assert [capture["version_id"] for capture in line["versions"]] == [reused]
    assert line["versions"][0]["unverified_predecessor"]
    print(
        "Version transitions passed: scope grants, exact evidence, retries, late resolution, and intervening writes."
    )


if __name__ == "__main__":
    if sys.argv[1] == "denied":
        check_denied()
    else:
        check_transitions(Path(sys.argv[1]))
