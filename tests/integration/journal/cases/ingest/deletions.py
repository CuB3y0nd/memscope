"""Check a native deletion alongside immutable historical evidence."""

import json
import uuid

from transport.http import (
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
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
    path = f"events/{SOURCE_ID}/{deletion['event_id']}"
    recorded = request(path, token=READ_TOKEN)
    assert recorded["observation"] == deletion
    assert "observed_version_id" not in recorded

    submit([write])
    version = captured_version(write["event_id"])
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
        "Native deletion passed: late write, exact scope, retries, and retained history."
    )


if __name__ == "__main__":
    deletion_evidence()
