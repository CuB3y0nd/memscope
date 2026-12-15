"""Prepare an imported snapshot for the first-connection browser control."""

import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from fixtures.snapshots import import_snapshot
from memscope import MemScope
from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    FIXTURE,
    READ_TOKEN,
    SOURCE_ID,
    request,
)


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
    with TemporaryDirectory() as scratch:
        config = Path(scratch) / "memscope-sdk.toml"
        config.write_text(
            f"version = 1\njournal_url = {json.dumps(BASE_URL)}\n"
            'target = "connection-test"\n[execution]\n'
            f"id = {json.dumps(EXECUTION_SOURCE)}\n"
            'token_env = "TEST_EXECUTION_GRANT"\n',
            encoding="utf-8",
        )
        os.environ["MEMSCOPE_CONFIG"] = str(config)
        os.environ["TEST_EXECUTION_GRANT"] = EXECUTION_TOKEN
        sdk = MemScope()
        try:
            assert sdk.status == "configured"
            deadline = monotonic() + 5
            while monotonic() < deadline:
                sources = request("settings", token=READ_TOKEN)[
                    "capture_sources"
                ]
                if sources["execution_connection_confirmed"]:
                    return
                sleep(0.05)
            raise AssertionError(f"SDK did not reach the Journal: {sdk.issues}")
        finally:
            sdk.finish()


if __name__ == "__main__":
    if sys.argv[1:] == ["connect"]:
        connect()
    else:
        seed()
