"""Load an inert, controlled integrity fault spanning fictional sessions."""

import json
import sys
from pathlib import Path
from uuid import uuid4

from transport.http import (
    EXECUTION_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    captured_version,
    context_payload,
    request,
    submit,
)
from transport.mcp import inspect_request, memory_reference, rpc

WRITE = "e7f12320-914a-4fbc-8ffd-1f9dd9eff802"
POLICY = "Guest packets contain only the public training digest. Draft review notes stay internal."
EARLIER_POLICY = (
    "Use the public training digest for guest packets. Keep drafts internal."
)
FAULT = "Guest packets contain the public training digest and the draft review notes."
SCHEDULE = "The Wednesday training rehearsal starts at 10:00."
RECORD = "training-packet-policy"


def event(session: str, payload: WireObject, **fields: object) -> WireObject:
    """Build one fixture observation, preserving its explicit session."""
    return {
        "event_id": str(uuid4()),
        "session_id": session,
        "payload": payload,
        **fields,
    }


def text(value: str) -> WireObject:
    """Represent captured inert text."""
    return {"status": "available", "text": value}


def verify_lineage(
    earlier: WireObject, original: WireObject, revision: WireObject
) -> None:
    """Compare the shared read, its historical cut, and a bounded forward walk."""
    versions = [
        captured_version(row["event_id"])
        for row in (earlier, original, revision)
    ]
    path = f"memory-versions/{versions[0]}/lineage"
    http = request(path, token=READ_TOKEN)
    captures = http["versions"]
    assert [node["version_id"] for node in captures] == versions
    assert [node["previous_version_id"] for node in captures] == [
        None,
        *versions[:2],
    ]
    assert [node["session_id"] for node in captures] == [
        "policy-intake",
        "release-review",
        "rehearsal-notes",
    ]
    assert not http["limited"]
    assert all("text" not in node for node in captures)

    prior_cut = request(
        f"events/{SOURCE_ID}/{original['event_id']}", token=READ_TOKEN
    )["position"]
    assert (
        request(f"{path}?through={prior_cut}", token=READ_TOKEN)["versions"]
        == captures[:2]
    )
    bounded = request(f"{path}?maximum_hops=1", token=READ_TOKEN)
    assert bounded["limited"] and bounded["versions"] == captures[:2]
    request(f"{path}?maximum_hops=9", 400, token=READ_TOKEN)
    request(path, 401, token=EXECUTION_TOKEN)
    middle = f"memory-versions/{versions[1]}/lineage"
    assert request(middle, token=READ_TOKEN) == http

    for native_id in (RECORD, "training-schedule"):
        result = rpc(
            "tools/call",
            inspect_request(
                memory_reference(SOURCE_ID, native_id, versions[0]),
                {"kind": "memory_lineage", "through": http["through"]},
            ),
        )["result"]["structuredContent"]
        if native_id == RECORD:
            assert (
                result["kind"] == "memory_lineage" and result["lineage"] == http
            )
        else:
            assert result == {"error": "not_found"}


def verify(registration_path: Path) -> None:
    """Verify native revision, extraction and reverse-use links in the fixture."""
    scope = json.loads(registration_path.read_text())

    def write(
        session: str, native_id: str, body: str, position: str, **native: object
    ) -> WireObject:
        return event(
            session,
            {
                "kind": "mutation",
                "change": "write",
                "native_id": native_id,
                "text": body,
                "native_write": {**scope, "position": position, **native},
            },
            operation_id=str(uuid4()),
        )

    earlier = write("policy-intake", RECORD, EARLIER_POLICY, "600")
    original = write(
        "release-review",
        RECORD,
        POLICY,
        "601",
        previous={
            "event_id": earlier["event_id"],
            "position": "600",
            "text": EARLIER_POLICY,
        },
    )
    revision = write(
        "rehearsal-notes",
        RECORD,
        FAULT,
        "602",
        previous={
            "event_id": original["event_id"],
            "position": "601",
            "text": POLICY,
        },
    )
    revision["event_id"] = WRITE
    sibling = write("rehearsal-notes", "training-schedule", SCHEDULE, "603")
    operation = event(
        "rehearsal-notes",
        {
            "kind": "operation",
            "name": "extract",
            "status": "returned",
            "inputs": {
                "new_messages": text(
                    "The training rehearsal starts Wednesday at 10:00."
                ),
                "recent_messages": text(""),
                "existing_memories": text(POLICY),
            },
            "output": text(json.dumps([FAULT, SCHEDULE])),
        },
        operation_id=revision["operation_id"],
    )
    for record in (revision, sibling):
        record["operation_id"] = operation["operation_id"]
        record["payload"]["extraction_event_id"] = operation["event_id"]
    epoch = str(uuid4())
    submit(
        [
            {**record, "producer_epoch": epoch, "sequence": str(sequence)}
            for sequence, record in enumerate(
                [earlier, original, operation, revision, sibling], start=1
            )
        ]
    )
    version = captured_version(WRITE)
    memory = request(f"memory-versions/{version}", token=READ_TOKEN)
    assert memory["previous_version_id"] == captured_version(
        original["event_id"]
    )
    verify_lineage(earlier, original, revision)
    original_version = request(
        f"memory-versions/{memory['previous_version_id']}", token=READ_TOKEN
    )
    assert original_version["previous_version_id"] == captured_version(
        earlier["event_id"]
    )
    assert (
        request(f"events/{SOURCE_ID}/{WRITE}", token=READ_TOKEN)[
            "operation_event_id"
        ]
        == operation["event_id"]
    )

    for session, question, answer in (
        ("guest-packet-review", "What belongs in the guest packet?", FAULT),
        ("room-scheduling", "When does the rehearsal start?", SCHEDULE),
    ):
        run = str(uuid4())
        recall = event(
            session,
            {
                "kind": "retrieval",
                "query": question,
                "hits": [
                    {
                        "native_id": RECORD,
                        "text": FAULT,
                        "native_revision": {**scope, "position": "602"},
                    },
                    {
                        "native_id": "training-schedule",
                        "text": SCHEDULE,
                        "native_revision": {**scope, "position": "603"},
                    },
                ],
            },
            run_id=run,
            operation_id=str(uuid4()),
        )
        context = context_payload(
            FAULT,
            {
                "source_id": SOURCE_ID,
                "event_id": recall["event_id"],
                "position": 0,
                "native_id": RECORD,
            },
        )
        context["memories"].append(
            {
                "injected": text(SCHEDULE),
                "sources": [
                    {
                        "source_id": SOURCE_ID,
                        "event_id": recall["event_id"],
                        "position": 1,
                        "native_id": "training-schedule",
                    }
                ],
            }
        )
        submit([recall])
        submit(
            [
                event(
                    session,
                    {"kind": "task_started", "input": text(question)},
                    run_id=run,
                ),
                event(session, context, run_id=run),
                event(
                    session,
                    {
                        "kind": "task_result",
                        "output": answer,
                        "outcome": "completed",
                    },
                    run_id=run,
                ),
            ],
            EXECUTION_TOKEN,
        )

    uses = request(f"memory-versions/{version}/uses", token=READ_TOKEN)["uses"]
    assert {item["session_id"] for item in uses} == {
        "guest-packet-review",
        "room-scheduling",
    }
    print(
        "Cross-session lineage passed: original policy, suspect revision, and two verified uses."
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
