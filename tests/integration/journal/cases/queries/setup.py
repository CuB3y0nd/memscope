"""Prepare an imported snapshot for the first-connection browser control."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures.snapshots import import_snapshot
from transport.http import FIXTURE, SOURCE_ID


def main() -> None:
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


if __name__ == "__main__":
    main()
