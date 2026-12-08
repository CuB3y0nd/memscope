"""Check a native deletion alongside immutable historical evidence."""

import json
import uuid
from urllib.parse import urlencode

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


def deletion_evidence() -> None:
    """Keep the previous version readable and the current native state unknown."""
    write, deletion = json.loads(
        FIXTURE.with_name("deletion-observations.json").read_text()
    )["events"]
    request("events", 401, token=EXECUTION_TOKEN, events=[deletion])
    receipts = submit([deletion])
    assert submit([deletion]) == receipts
    event_path = f"events/{SOURCE_ID}/{deletion['event_id']}"
    recorded = request(event_path, token=READ_TOKEN)
    assert recorded["observation"] == deletion
    assert "observed_version_id" not in recorded
    assert recorded["deletion_history"] == {"versions": [], "truncated": False}

    same_text = _with_native_id(write, "another-native-record")
    submit([same_text])
    snapshot = request("events/page?limit=1", token=READ_TOKEN)
    assert snapshot["events"][0]["observation"] == same_text
    assert "deletion_history" not in snapshot["events"][0]
    submit([write])
    after = urlencode({"limit": 1, "after": snapshot["next_cursor"]})
    earlier = request(f"events/page?{after}", token=READ_TOKEN)["events"][0]
    assert earlier["observation"] == deletion
    assert earlier["deletion_history"] == {"versions": [], "truncated": False}

    version = captured_version(write["event_id"])
    assert request(event_path, token=READ_TOKEN)["deletion_history"] == {
        "versions": [{"version_id": version, "text": write["payload"]["text"]}],
        "truncated": False,
    }
    path = f"memory-versions/{version}"
    assert request(path, token=READ_TOKEN)["text"] == write["payload"]["text"]
    head = request(f"{path}/head", token=READ_TOKEN)
    assert head["status"] == "unknown"
    assert head["deletion"] == {
        "source_id": SOURCE_ID,
        "event_id": deletion["event_id"],
    }
    other = json.loads(FIXTURE.read_text())["events"][0]
    other_version = captured_version(other["event_id"])
    other_head = request(
        f"memory-versions/{other_version}/head", token=READ_TOKEN
    )
    assert "deletion" not in other_head

    invalid = {
        **deletion,
        "event_id": str(uuid.uuid4()),
        "payload": {
            **deletion["payload"],
            "text": "A deletion cannot create a version",
        },
    }
    request("events", 400, token=INGEST_TOKEN, events=[invalid])
    print(
        "Native deletion passed: snapshot, late write, exact scope, retries, and retained history."
    )


def deletion_history_limits() -> None:
    """Bound the Timeline preview and detail independently."""
    write, deletion = json.loads(
        FIXTURE.with_name("deletion-observations.json").read_text()
    )["events"]
    identity = str(uuid.uuid4())
    history = []
    writes = []
    for i in range(21):
        observed = _with_native_id(write, identity)
        observed["payload"]["text"] = f"Observed text {i + 1}"
        writes.append(observed)
    deleted = _with_native_id(deletion, identity)
    for receipt, observation in zip(submit(writes), writes, strict=True):
        history.append(
            {
                "version_id": captured_version(receipt["event_id"]),
                "text": observation["payload"]["text"],
            }
        )
    submit([deleted])
    preview = request("events/page?limit=1", token=READ_TOKEN)["events"][0]
    assert preview["observation"] == deleted
    assert preview["deletion_history"] == {
        "versions": history[-1:],
        "truncated": True,
    }
    detail = request(
        f"events/{SOURCE_ID}/{deleted['event_id']}", token=READ_TOKEN
    )
    assert detail["deletion_history"] == {
        "versions": history[:0:-1],
        "truncated": True,
    }
    print(
        "Deletion history limits passed: one preview and twenty detail versions."
    )


def _with_native_id(event: WireObject, native_id: str) -> WireObject:
    return {
        **event,
        "event_id": str(uuid.uuid4()),
        "payload": {**event["payload"], "native_id": native_id},
    }


if __name__ == "__main__":
    deletion_evidence()
    deletion_history_limits()
