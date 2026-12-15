"""Prepare an imported snapshot for the first-connection browser control."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures.snapshots import import_snapshot
from memscope import MemScope
from transport.http import EXECUTION_SOURCE, FIXTURE, SOURCE_ID
from transport.sdk import sdk_environment


def seed() -> None:
    """Seed retained state without producing application capture evidence."""
    fixture = FIXTURE.with_name("snapshot-observations.json")
    (event,) = json.loads(fixture.read_text(encoding="utf-8"))["events"]
    payload = event["payload"]
    with TemporaryDirectory() as scratch:
        directory = Path(scratch)
        (directory / "native.archive").write_bytes(b"abc")
        import_snapshot(
            directory,
            {
                "schema_version": 1,
                "source_id": SOURCE_ID,
                "event_id": event["event_id"],
                "readback": {
                    "kind": "record",
                    "native_id": payload["native_id"],
                    "text": payload["text"],
                },
                "snapshot": payload["snapshot"],
            },
        )


def connect() -> None:
    """Start the actual SDK without invoking a task or a memory client."""
    with sdk_environment():
        sdk = MemScope()
        try:
            assert sdk.wait_until_ready(3), sdk.issues
            assert sdk.execution_source == EXECUTION_SOURCE
        finally:
            sdk.finish()


if __name__ == "__main__":
    if sys.argv[1:] == ["connect"]:
        connect()
    else:
        seed()
