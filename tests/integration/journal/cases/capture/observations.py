"""Check authorized Journal ingestion and immutable evidence links."""

import copy
import json
import uuid
from typing import Any

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    captured_version,
    recall_for,
    request,
)


def smoke() -> None:
    """Verify authorization, idempotency, exclusive references, and atomic conflicts."""
    assert request("health") == {"status": "ok"}
    write, recall = json.loads(FIXTURE.read_text())["events"]
    assert request("events", token=READ_TOKEN)["events"] == [], (
        "Use an empty Journal database"
    )
    request("events", 401, token=INGEST_TOKEN)
    request("events", 401, token=READ_TOKEN, events=[recall])
    request("events", 401, events=[recall])

    receipts = request("events", token=INGEST_TOKEN, events=[recall])
    assert receipts[0]["position"] == "1"
    assert request("events", token=INGEST_TOKEN, events=[recall]) == receipts
    recall_path = f"events/{SOURCE_ID}/{recall['event_id']}"
    recorded = request(recall_path, token=READ_TOKEN)
    assert recorded["observation"] == recall
    assert recorded["recall_versions"] == [None, None]
    request(f"events/wrong-source/{recall['event_id']}", 404, token=READ_TOKEN)

    missing = recall.copy()
    missing.pop("operation_id")
    for rejected in (
        missing,
        {**recall, "operation_id": "not-a-uuid"},
        {**recall, "operation_id": recall["event_id"]},
    ):
        request("events", 400, token=INGEST_TOKEN, events=[rejected])
    for field in ("native_scope", "scope_lifecycle"):
        outside = copy.deepcopy(recall)
        outside["payload"]["hits"][0]["native_revision"][field] = str(
            uuid.uuid4()
        )
        request("events", 401, token=INGEST_TOKEN, events=[outside])
    for value in ("-1", "1.0", "01", "+1", "18446744073709551616", 0):
        invalid_revision = copy.deepcopy(recall)
        invalid_revision["payload"]["hits"][0]["native_revision"][
            "position"
        ] = value
        # A number fails JSON decoding. Malformed decimal strings reach Core.
        expected_status = 400 if isinstance(value, str) else 422
        request(
            "events",
            expected_status,
            token=INGEST_TOKEN,
            events=[invalid_revision],
        )
    different_operation = {**recall, "operation_id": str(uuid.uuid4())}
    request("events", 409, token=INGEST_TOKEN, events=[different_operation])
    assert request(recall_path, token=READ_TOKEN) == recorded

    write_receipts = request("events", token=INGEST_TOKEN, events=[write])
    assert [receipt["position"] for receipt in write_receipts] == ["2"]
    version_id = captured_version(write["event_id"])
    assert version_id != write["event_id"]
    request(f"memory-versions/{write['event_id']}", 404, token=READ_TOKEN)
    assert (
        request("events", token=INGEST_TOKEN, events=[write]) == write_receipts
    )
    assert captured_version(write["event_id"]) == version_id
    assert request(recall_path, token=READ_TOKEN)["recall_versions"] == [
        version_id,
        None,
    ]

    later = copy.deepcopy(write)
    later["payload"].pop("native_write")
    later["event_id"] = str(uuid.uuid4())
    later["payload"]["text"] = later["payload"]["text"].replace("west", "east")
    later["payload"]["native_times"]["updated_at"] = "2026-04-01T12:00:00Z"
    invalid = copy.deepcopy(later)
    invalid["payload"]["native_times"]["updated_at"] = "2026-02-30T12:00:00Z"
    request("events", 400, token=INGEST_TOKEN, events=[later, invalid])
    conflict = {**later, "event_id": write["event_id"]}
    request("events", 409, token=INGEST_TOKEN, events=[later, conflict])
    request(f"events/{SOURCE_ID}/{later['event_id']}", 404, token=READ_TOKEN)
    assert (
        request("events", token=INGEST_TOKEN, events=[later])[0]["position"]
        == "3"
    )

    later_id = captured_version(later["event_id"])
    assert later_id != version_id
    updated = request(f"memory-versions/{later_id}", token=READ_TOKEN)
    assert updated["text"] == later["payload"]["text"]
    assert updated["native_times"] == later["payload"]["native_times"]
    version_path = f"memory-versions/{version_id}"
    version = request(version_path, token=READ_TOKEN)
    assert version["text"] == write["payload"]["text"]
    assert version["captured_by"] == write["event_id"]
    assert version["native_times"] == write["payload"]["native_times"]
    capture = request(
        f"events/{SOURCE_ID}/{write['event_id']}", token=READ_TOKEN
    )
    assert (
        capture["observation"]["payload"]["native_times"]
        == version["native_times"]
    )
    assert request(recall_path, token=READ_TOKEN)["recall_versions"] == [
        version_id,
        None,
    ]
    assert len(request("events", token=READ_TOKEN)["events"]) == 3
    without_times = copy.deepcopy(later)
    without_times["event_id"] = str(uuid.uuid4())
    without_times["payload"].pop("native_times")
    request("events", token=INGEST_TOKEN, events=[without_times])
    without_times_id = captured_version(without_times["event_id"])
    assert "native_times" not in request(
        f"memory-versions/{without_times_id}", token=READ_TOKEN
    )
    print(
        "Journal smoke passed: authorization, late links, retries, conflicts, and old versions."
    )


def run_smoke() -> None:
    """Check task evidence, delayed bindings, and rejection of false provenance."""
    fixture = json.loads(FIXTURE.with_name("run-observations.json").read_text())
    context, decision, *terminal_results = fixture["events"]
    write, recall = json.loads(FIXTURE.read_text())["events"]
    original_recall = recall["event_id"]
    recall = recall_for(context, recall)
    version_id = captured_version(write["event_id"])
    uses_path = f"memory-versions/{version_id}/uses"
    run_id = context["run_id"]
    path = f"runs/{EXECUTION_SOURCE}/{run_id}"

    def append(events: list[WireObject], status: int = 200) -> Any:
        return request("events", status, token=EXECUTION_TOKEN, events=events)

    request(
        "events", 400, token=EXECUTION_TOKEN, events=[context], schema_version=2
    )
    backend_only = request(path, token=READ_TOKEN)
    assert not backend_only["contexts"] and backend_only["result"] is None
    assert backend_only["recalls"]["searches"][0]["event_id"] == original_recall
    context_receipt = append([context])
    assert append([context]) == context_receipt
    partial = request(path, token=READ_TOKEN)
    assert (
        partial["contexts"][0]["memories"][0]["sources"][0] is None
        and partial["result"] is None
    )
    assert [
        search["event_id"] for search in partial["recalls"]["searches"]
    ] == [original_recall]
    assert (
        partial["contexts"][0]["memories"][0]["injected"]["text"]
        == context["payload"]["memories"][0]["injected"]["text"]
    )
    assert request(uses_path, token=READ_TOKEN)["uses"] == []

    request("events", token=INGEST_TOKEN, events=[recall])
    first_uses = request(uses_path, token=READ_TOKEN)["uses"]
    assert [use["run_id"] for use in first_uses] == [run_id]
    assert first_uses[0]["context_event_id"] == context["event_id"]
    bad_session = {**decision, "session_id": "another-session"}
    append([bad_session], 409)
    oversized = copy.deepcopy(decision)
    oversized["payload"]["output"] = {"content": "x" * 8192}
    append([oversized], 400)
    append([decision])
    run = request(path, token=READ_TOKEN)
    assert run["recalls"] == {
        "searches": [
            {
                "source_id": SOURCE_ID,
                "event_id": event_id,
                "query": recall["payload"]["query"],
                "hits": [
                    {
                        "native_id": hit["native_id"],
                        "text": hit["text"],
                        "version_id": version,
                    }
                    for hit, version in zip(
                        recall["payload"]["hits"],
                        [version_id, None],
                        strict=True,
                    )
                ],
            }
            for event_id in (recall["event_id"], original_recall)
        ],
        "truncated": False,
    }
    assert run["contexts"][0]["memories"][0]["sources"][0] == {
        "source_id": SOURCE_ID,
        "event_id": recall["event_id"],
        "position": 0,
        "version_id": version_id,
    }
    assert run["result"]["output"] == decision["payload"]["output"]
    assert run["result"]["outcome"] == "completed"
    for terminal in terminal_results:
        result = terminal["payload"]
        terminal_path = f"runs/{EXECUTION_SOURCE}/{terminal['run_id']}"
        request("events", 401, token=INGEST_TOKEN, events=[terminal])
        receipts = append([terminal])
        assert append([terminal]) == receipts
        empty_search = None
        if result["outcome"] == "cancelled":
            empty_search = {
                "event_id": str(uuid.uuid4()),
                "operation_id": str(uuid.uuid4()),
                "session_id": terminal["session_id"],
                "run_id": terminal["run_id"],
                "payload": {
                    **recall["payload"],
                    "hits": [],
                },
            }
            request("events", token=INGEST_TOKEN, events=[empty_search])
        observed = request(terminal_path, token=READ_TOKEN)
        assert not observed["contexts"]
        assert observed["recalls"] == {
            "truncated": False,
            "searches": [
                {
                    "source_id": SOURCE_ID,
                    "event_id": empty_search["event_id"],
                    "query": empty_search["payload"]["query"],
                    "hits": [],
                }
            ]
            if empty_search
            else [],
        }
        assert observed["result"] == {
            "event_id": terminal["event_id"],
            "outcome": result["outcome"],
            "output": None,
        }
        conflicting = copy.deepcopy(terminal)
        conflicting["payload"]["outcome"] = "completed"
        append([conflicting], 409)
    expanded = request("events?include_runs=true", token=READ_TOKEN)["events"]
    assert {"context_use", "task_result"} <= {
        event["observation"]["payload"]["kind"] for event in expanded
    }
    append([{**decision, "event_id": str(uuid.uuid4())}], 409)
    request(path, 401, token=INGEST_TOKEN)
    request(f"runs/unknown-source/{run_id}", 404, token=READ_TOKEN)

    for case in ("position", "native_id", "session", "version_unknown"):
        claim = copy.deepcopy(context)
        claim["event_id"] = str(uuid.uuid4())
        payload = claim["payload"]
        claim["run_id"] = str(uuid.uuid4())
        payload["invocation_id"] = str(uuid.uuid4())
        task_recall = recall_for(claim, recall)
        if case == "position":
            payload["memories"][0]["sources"][0]["position"] = 19
        elif case == "native_id":
            payload["memories"][0]["sources"][0]["native_id"] = (
                "a-different-record"
            )
        elif case == "session":
            claim["session_id"] = "another-session"
        else:
            payload["memories"][0]["sources"][0]["position"] = 1
        request("events", token=INGEST_TOKEN, events=[task_recall])
        if case == "session":
            append([claim], 409)
            continue
        append([claim])
        observed = request(
            f"runs/{EXECUTION_SOURCE}/{claim['run_id']}", token=READ_TOKEN
        )
        if case == "version_unknown":
            assert observed["contexts"][0]["memories"][0]["sources"][0] == {
                "source_id": SOURCE_ID,
                "event_id": task_recall["event_id"],
                "position": 1,
                "version_id": None,
            }
        else:
            assert (
                observed["contexts"][0]["memories"][0]["sources"][0] is None
            ), case

    assert request(uses_path, token=READ_TOKEN)["uses"] == first_uses
    write = json.loads(FIXTURE.read_text())["events"][0]
    write["event_id"] = str(uuid.uuid4())
    write["payload"]["native_write"]["position"] = "9007199254740994"
    request("events", token=INGEST_TOKEN, events=[write])
    other_id = captured_version(write["event_id"])
    assert (
        request(f"memory-versions/{other_id}/uses", token=READ_TOKEN)["uses"]
        == []
    )
    assert request(uses_path, token=READ_TOKEN)["uses"] == first_uses
    request(uses_path, 401, token=INGEST_TOKEN)
    request(f"memory-versions/{uuid.uuid4()}/uses", 404, token=READ_TOKEN)

    # Put the original use on an older Workbench page. Each newer use has
    # its own task and a native recall of the same version.
    newer = []
    recalls = []
    for _ in range(20):
        use = copy.deepcopy(context)
        use["event_id"] = str(uuid.uuid4())
        use["run_id"] = str(uuid.uuid4())
        use["payload"]["invocation_id"] = str(uuid.uuid4())
        recalls.append(recall_for(use, recall))
        newer.append(use)
    request("events", token=INGEST_TOKEN, events=recalls)
    append(newer)

    default_feed = request("events?limit=100", token=READ_TOKEN)["events"]
    assert {
        event["observation"]["payload"]["kind"] for event in default_feed
    } == {
        "mutation",
        "retrieval",
    }
    expanded = request("events?include_runs=true", token=READ_TOKEN)["events"]
    assert all(
        event["source_id"] == EXECUTION_SOURCE
        for event in expanded
        if event["observation"]["payload"]["kind"]
        in {"context_use", "task_result"}
    )
    print(
        "Run evidence smoke passed: late bindings, exact reverse uses, authorization, and event filters."
    )


if __name__ == "__main__":
    smoke()
    run_smoke()
