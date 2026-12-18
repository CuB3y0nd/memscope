"""Prepare an imported snapshot for the first-connection browser control."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures.snapshots import import_snapshot
from memscope import MemScope
from transport.http import (
    CAPTURE,
    EXECUTION_SOURCE,
    FIXTURE,
    READ_TOKEN,
    SOURCE_ID,
    request,
)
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


def verify_backend_scope() -> None:
    """Prove a backend-only SDK cannot obtain the execution grant."""
    grant = request("sdk/connect", token=CAPTURE["sdk"]["token"], body={})
    assert grant["backend"]["source"]["id"] == SOURCE_ID
    assert grant["execution"] is None
    sources = request("settings", token=READ_TOKEN)["capture_sources"]
    assert sources["backend_connection_confirmed"] is True
    assert sources["execution_connection_confirmed"] is False


if __name__ == "__main__":
    if sys.argv[1:] == ["connect"]:
        connect()
    elif sys.argv[1:] == ["verify-backend"]:
        verify_backend_scope()
    else:
        seed()
