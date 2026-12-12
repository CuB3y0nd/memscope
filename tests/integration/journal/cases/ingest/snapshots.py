"""Check a local snapshot from import through historical and current-state reads."""

import copy
import hashlib
import json
import subprocess
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

from transport.http import (
    EXECUTION_SOURCE,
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

ROOT = FIXTURE.parents[2]
VISIBLE_EVENT = "248f4c1c-6d3f-4e17-a7f0-7469d365f546"


def _import(
    directory: Path, manifest: WireObject, error: str | None = None
) -> WireObject:
    """Invoke the local admin command and assert its receipt or expected failure."""
    path = directory / "manifest.json"
    path.write_text(json.dumps(manifest))
    result = subprocess.run(
        [
            ROOT / "target/debug/memscope",
            "snapshot",
            "import",
            "--manifest",
            path,
            "--artifact-dir",
            directory,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if error is not None:
        assert result.returncode == 1 and error in result.stderr, result.stderr
        return {}
    assert result.returncode == 0, result.stderr
    receipt: WireObject = json.loads(result.stdout)
    return receipt


def _assert_snapshot_is_not_a_write(
    observation: WireObject, version: str
) -> None:
    """Show that a snapshot supplies state evidence without proving a write origin."""
    _, recall = json.loads(FIXTURE.read_text())["events"]
    (context, *_) = json.loads(
        FIXTURE.with_name("run-observations.json").read_text()
    )["events"]
    recall["event_id"] = str(uuid.uuid4())
    recall["operation_id"] = str(uuid.uuid4())
    context["event_id"] = str(uuid.uuid4())
    context["payload"]["invocation_id"] = str(uuid.uuid4())
    recall["run_id"] = context["run_id"] = str(uuid.uuid4())
    context["payload"]["memories"][0]["injected"]["text"] = observation[
        "payload"
    ]["text"]
    context["payload"]["memories"][0]["sources"][0].update(
        event_id=recall["event_id"],
        native_id=observation["payload"]["native_id"],
    )
    recall["payload"]["hits"] = [
        {
            "native_id": observation["payload"]["native_id"],
            "text": observation["payload"]["text"],
            "mutation_event_id": observation["event_id"],
        }
    ]
    submit([recall])
    submit([context], EXECUTION_TOKEN)
    recorded = request(
        f"events/{SOURCE_ID}/{recall['event_id']}", token=READ_TOKEN
    )
    assert recorded["recall_versions"] == [None]
    run = request(
        f"runs/{EXECUTION_SOURCE}/{context['run_id']}",
        token=READ_TOKEN,
    )
    assert run["contexts"][0]["memories"][0]["sources"][0]["version_id"] is None
    assert (
        request(f"memory-versions/{version}/uses", token=READ_TOKEN)["uses"]
        == []
    )


def snapshots() -> None:
    """Verify local authority, exact scope, artifact layout, and conservative staleness."""
    (observation,) = json.loads(
        FIXTURE.with_name("snapshot-observations.json").read_text()
    )["events"]
    native = observation["payload"]
    write = json.loads(FIXTURE.read_text())["events"][0]
    write["event_id"] = str(uuid.uuid4())
    write["sequence"] = "0"
    write["payload"].update(native_id=native["native_id"], text=native["text"])
    submit([write])
    old = captured_version(write["event_id"])
    page = request("events?limit=1", token=READ_TOKEN)
    native["snapshot"].update(
        through=page["through"],
        through_event={"source_id": SOURCE_ID, "event_id": write["event_id"]},
    )
    manifest = {
        "schema_version": 1,
        "source_id": SOURCE_ID,
        "event_id": observation["event_id"],
        "native_id": native["native_id"],
        "text": native["text"],
        "snapshot": native["snapshot"],
    }
    for token in (INGEST_TOKEN, EXECUTION_TOKEN, READ_TOKEN):
        request("events", 401, token=token, events=[observation])

    with TemporaryDirectory() as temporary:
        directory = Path(temporary)
        (directory / "native.archive").write_bytes(b"wrong")
        _import(directory, manifest, "length or checksum mismatch")
        (directory / "native.archive").write_bytes(b"abd")
        _import(directory, manifest, "length or checksum mismatch")
        (directory / "native.archive").write_bytes(b"abc")

        _import(
            directory,
            {**manifest, "source_id": EXECUTION_SOURCE},
            "invalid observation source",
        )
        bad_cut = copy.deepcopy(manifest)
        bad_cut["snapshot"]["through_event"]["event_id"] = str(uuid.uuid4())
        _import(directory, bad_cut, "invalid observation batch")
        unsafe = copy.deepcopy(manifest)
        unsafe["snapshot"]["artifacts"][0]["name"] = "../native.archive"
        _import(directory, unsafe, "invalid snapshot manifest")
        duplicate = copy.deepcopy(manifest)
        duplicate["snapshot"]["artifacts"] *= 2
        _import(directory, duplicate, "invalid snapshot manifest")
        request(
            f"events/{SOURCE_ID}/{observation['event_id']}",
            404,
            token=READ_TOKEN,
        )

        receipt = _import(directory, manifest)
        assert _import(directory, manifest) == receipt
        _import(
            directory,
            {**manifest, "text": "Conflicting text"},
            "different evidence",
        )
        exact = request(
            f"events/{SOURCE_ID}/{observation['event_id']}", token=READ_TOKEN
        )
        assert exact["observation"] == observation
        version = exact["observed_version_id"]
        assert old != version
        path = f"memory-versions/{version}/head"
        head = request(path, token=READ_TOKEN)
        assert head["status"] == "known_at_snapshot"
        assert head["snapshot"] == {
            "event": {
                "source_id": SOURCE_ID,
                "event_id": observation["event_id"],
            },
            "captured_at": native["snapshot"]["captured_at"],
        }
        old_head = request(f"memory-versions/{old}/head", token=READ_TOKEN)
        assert old_head == {
            "status": "unknown",
            "reason": "no_verified_baseline",
        }
        request(
            "events",
            token=INGEST_TOKEN,
            gaps=[
                {
                    "gap_id": str(uuid.uuid4()),
                    "producer_id": write["producer_id"],
                    "producer_epoch": write["producer_epoch"],
                    "first_sequence": "0",
                    "last_sequence": "0",
                    "reason": "acknowledgement_unconfirmed",
                }
            ],
        )
        assert request(path, token=READ_TOKEN) == head
        _assert_snapshot_is_not_a_write(observation, version)
        unrelated = {
            **write,
            "event_id": str(uuid.uuid4()),
            "sequence": "1",
            "payload": {**write["payload"], "native_id": "other-scope-id"},
        }
        submit([unrelated])
        assert request(path, token=READ_TOKEN) == head
        unrelated_id = captured_version(unrelated["event_id"])
        assert (
            request(f"memory-versions/{unrelated_id}/head", token=READ_TOKEN)[
                "status"
            ]
            == "unknown"
        )
        submit([{**write, "event_id": str(uuid.uuid4()), "sequence": "2"}])
        assert request(path, token=READ_TOKEN) == {
            **head,
            "status": "unknown",
            "reason": "unverified_after_snapshot",
        }
        _, deletion = json.loads(
            FIXTURE.with_name("deletion-observations.json").read_text()
        )["events"]
        deletion["event_id"] = str(uuid.uuid4())
        deletion["payload"]["native_id"] = native["native_id"]
        submit([deletion])
        recorded = request(
            f"events/{SOURCE_ID}/{deletion['event_id']}", token=READ_TOKEN
        )
        historical = recorded["deletion_history"]["versions"]
        assert old in {entry["version_id"] for entry in historical}
        assert version not in {entry["version_id"] for entry in historical}

        current = request("events?limit=1", token=READ_TOKEN)
        coverage_snapshot = copy.deepcopy(manifest)
        coverage_snapshot.update(
            event_id=str(uuid.uuid4()), native_id="coverage-snapshot"
        )
        coverage_snapshot["snapshot"].update(
            through=current["through"],
            through_event={
                "source_id": current["events"][0]["source_id"],
                "event_id": current["events"][0]["observation"]["event_id"],
            },
        )
        _import(directory, coverage_snapshot)
        captured = captured_version(coverage_snapshot["event_id"])
        covered_head = f"memory-versions/{captured}/head"
        before_gap = request(covered_head, token=READ_TOKEN)
        assert before_gap["status"] == "known_at_snapshot"
        gap = {
            "gap_id": str(uuid.uuid4()),
            "producer_id": str(uuid.uuid4()),
            "producer_epoch": str(uuid.uuid4()),
            "first_sequence": "0",
            "last_sequence": "0",
            "reason": "queue_full",
        }
        request(
            "events",
            token=EXECUTION_TOKEN,
            gaps=[{**gap, "reason": "acknowledgement_unconfirmed"}],
        )
        assert request(covered_head, token=READ_TOKEN) == before_gap
        request("events", token=INGEST_TOKEN, gaps=[gap])
        assert request(covered_head, token=READ_TOKEN) == {
            **before_gap,
            "status": "unknown",
            "reason": "unverified_after_snapshot",
        }

        # The current cut is a report position. Anchor the imported snapshot
        # to the latest actual observation and leave it for the browser check.
        current = request("events?limit=1", token=READ_TOKEN)
        assert int(current["through"]) > int(current["events"][0]["position"])
        multi = copy.deepcopy(coverage_snapshot)
        multi.update(event_id=VISIBLE_EVENT, native_id="snapshot-browser")
        multi["snapshot"].update(
            through=current["through"],
            through_event={
                "source_id": current["events"][0]["source_id"],
                "event_id": current["events"][0]["observation"]["event_id"],
            },
        )
        multi["snapshot"]["artifacts"].append(
            {
                "name": "index.metadata",
                "byte_length": "5",
                "sha256": hashlib.sha256(b"extra").hexdigest(),
            }
        )
        (directory / "index.metadata").write_bytes(b"wrong")
        _import(directory, multi, "length or checksum mismatch")
        (directory / "index.metadata").write_bytes(b"extra")
        _import(directory, multi)
    print(
        "Snapshots passed: local authority, artifact lists, exact scope, idempotence, and later capture gaps."
    )


if __name__ == "__main__":
    snapshots()
