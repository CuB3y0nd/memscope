"""Verify that the Journal resolves only authorized recall origins."""

import copy
import json
import uuid

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    context_payload,
    request,
)


def distinct_revisions() -> None:
    """Check the original slot, its full-width receipt and exact native ID."""
    write, recall = json.loads(FIXTURE.read_text())["events"]
    write["event_id"] = str(uuid.uuid4())
    write["payload"]["native_id"] = "revision-boundary"
    position = "18446744073709551615"
    write["payload"]["native_write"]["position"] = position
    receipt = recall["payload"]["hits"][0]["native_revision"]
    receipt["position"] = position
    hit = {
        "native_id": write["payload"]["native_id"],
        "text": write["payload"]["text"],
        "native_revision": receipt,
    }
    recall["event_id"] = str(uuid.uuid4())
    recall["operation_id"] = str(uuid.uuid4())
    recall["run_id"] = str(uuid.uuid4())
    recall["payload"]["hits"] = [
        hit,
        {
            **hit,
            "native_revision": {**receipt, "position": "18446744073709551614"},
        },
        {**hit, "text": "A distinct record."},
        {**hit, "native_id": "same-position-elsewhere"},
        {**hit, "native_revision": None},
        hit,
    ]
    request("events", token=INGEST_TOKEN, events=[write, recall])
    version = request(
        f"events/{SOURCE_ID}/{write['event_id']}", token=READ_TOKEN
    )["observed_version_id"]
    assert version
    actual = request(
        f"events/{SOURCE_ID}/{recall['event_id']}", token=READ_TOKEN
    )
    assert actual["observation"] == recall
    assert actual["recall_versions"] == [
        version,
        None,
        None,
        None,
        None,
        version,
    ]


def cross_source_origin() -> None:
    """Resolve late recall evidence within the task and its registered sources."""
    _, recall = json.loads(FIXTURE.read_text())["events"]
    context = json.loads(
        FIXTURE.with_name("run-observations.json").read_text()
    )["events"][0]
    context["event_id"] = str(uuid.uuid4())
    context["payload"]["invocation_id"] = str(uuid.uuid4())
    recall["event_id"] = context["event_id"]
    recall["operation_id"] = str(uuid.uuid4())
    recall["payload"]["hits"][0]["native_revision"] = None
    context["run_id"] = str(uuid.uuid4())
    recall["run_id"] = context["run_id"]
    context["payload"]["memories"][0]["sources"][0].update(
        source_id=SOURCE_ID, event_id=recall["event_id"]
    )
    path = f"runs/{EXECUTION_SOURCE}/{context['run_id']}"

    request("events", 401, token=INGEST_TOKEN, events=[context])
    request("events", 401, token=EXECUTION_TOKEN, events=[recall])
    request("events", 401, token=EXECUTION_TOKEN, events=[context, recall])
    request(path, 404, token=READ_TOKEN)
    request("events", token=EXECUTION_TOKEN, events=[context])
    request(path, 401, token=EXECUTION_TOKEN)
    assert (
        request(path, token=READ_TOKEN)["contexts"][0]["memories"][0][
            "sources"
        ][0]
        is None
    )
    request("events", token=INGEST_TOKEN, events=[recall])
    link = request(path, token=READ_TOKEN)["contexts"][0]["memories"][0][
        "sources"
    ][0]
    assert link == {
        "source_id": SOURCE_ID,
        "event_id": recall["event_id"],
        "position": 0,
        "version_id": None,
    }
    assert (
        request(
            f"events/{EXECUTION_SOURCE}/{context['event_id']}",
            token=READ_TOKEN,
        )["observation"]
        == context
    )
    assert (
        request(f"events/{SOURCE_ID}/{recall['event_id']}", token=READ_TOKEN)[
            "observation"
        ]
        == recall
    )
    for case in (
        "different-task",
        "different-session",
        "unregistered-source",
        "wrong-kind",
    ):
        claim = copy.deepcopy(context)
        hit = copy.deepcopy(recall)
        claim["event_id"] = str(uuid.uuid4())
        claim["payload"]["invocation_id"] = str(uuid.uuid4())
        hit["event_id"] = str(uuid.uuid4())
        hit["operation_id"] = str(uuid.uuid4())
        claim["payload"]["memories"][0]["sources"][0]["event_id"] = hit[
            "event_id"
        ]
        claim["run_id"] = hit["run_id"] = str(uuid.uuid4())
        if case == "different-task":
            hit["run_id"] = recall["run_id"]
        elif case == "different-session":
            hit["session_id"] = "different-session"
        elif case == "unregistered-source":
            claim["payload"]["memories"][0]["sources"][0]["source_id"] = (
                "other-target"
            )
        else:
            claim["payload"]["memories"][0]["sources"][0]["source_id"] = (
                EXECUTION_SOURCE
            )
            claim["payload"]["memories"][0]["sources"][0]["event_id"] = context[
                "event_id"
            ]
        request("events", token=INGEST_TOKEN, events=[hit])
        if case == "different-session":
            request("events", 409, token=EXECUTION_TOKEN, events=[claim])
            continue
        request("events", token=EXECUTION_TOKEN, events=[claim])
        observed = request(
            f"runs/{EXECUTION_SOURCE}/{claim['run_id']}",
            token=READ_TOKEN,
        )
        assert observed["contexts"][0]["memories"][0]["sources"][0] is None, (
            case
        )
        searches = observed["recalls"]["searches"]
        if case == "different-task":
            assert searches == [], case
        else:
            assert [search["event_id"] for search in searches] == [
                hit["event_id"]
            ], case
    print(
        "Source scope passed: role grants, late links, source-local event IDs, and task isolation."
    )


def recall_search_limit() -> None:
    """Bound Journal searches after filtering against a run's recorded session."""
    _, template = json.loads(FIXTURE.read_text())["events"]
    run = str(uuid.uuid4())
    session = "bounded-recall-session"
    result = {
        "event_id": str(uuid.uuid4()),
        "session_id": session,
        "run_id": run,
        "payload": {
            "kind": "task_result",
            "outcome": "completed",
            "output": None,
        },
    }
    searches = [
        {
            "event_id": str(uuid.uuid4()),
            "operation_id": str(uuid.uuid4()),
            "session_id": session,
            "run_id": run,
            "payload": {**template["payload"], "hits": []},
        }
        for _ in range(6)
    ]
    different_session = {
        **searches[-1],
        "event_id": str(uuid.uuid4()),
        "operation_id": str(uuid.uuid4()),
        "session_id": "different-session",
    }
    request(
        "events", 409, token=INGEST_TOKEN, events=[*searches, different_session]
    )
    path = f"runs/{EXECUTION_SOURCE}/{run}"
    request(path, 404, token=READ_TOKEN)
    request("events", token=INGEST_TOKEN, events=searches)
    backend_only = request(path, token=READ_TOKEN)
    assert backend_only["start"] is None and backend_only["result"] is None
    assert len(backend_only["recalls"]["searches"]) == 5
    request("events", token=EXECUTION_TOKEN, events=[result])
    evidence = request(path, token=READ_TOKEN)
    assert not evidence["contexts"]
    assert evidence["recalls"]["truncated"] is True
    assert [item["event_id"] for item in evidence["recalls"]["searches"]] == [
        event["event_id"] for event in reversed(searches[1:])
    ]


def model_invocations() -> None:
    """Retain actual request identities, and bound reads without hiding overflow."""
    run_id = str(uuid.uuid4())
    session_id = str(uuid.uuid4())
    events: list[WireObject] = [
        {
            "event_id": str(uuid.uuid4()),
            "run_id": run_id,
            "session_id": session_id,
            "payload": context_payload(
                "The submitted fragment is the same on retry."
            ),
        }
        for _ in range(9)
    ]
    invalid = copy.deepcopy(events[0])
    invalid["payload"]["invocation_id"] = "outside-canonical-uuid-format"
    request("events", 400, token=EXECUTION_TOKEN, events=[invalid])
    request(
        "events",
        400,
        token=EXECUTION_TOKEN,
        events=[{**events[0], "run_id": None}],
    )

    receipts = request("events", token=EXECUTION_TOKEN, events=events)
    assert request("events", token=EXECUTION_TOKEN, events=events) == receipts
    duplicate = {**events[0], "event_id": str(uuid.uuid4())}
    request("events", 409, token=EXECUTION_TOKEN, events=[duplicate])

    wrong_run = {**duplicate, "run_id": str(uuid.uuid4())}
    request("events", 409, token=EXECUTION_TOKEN, events=[wrong_run])
    request(
        f"runs/{EXECUTION_SOURCE}/{wrong_run['run_id']}", 404, token=READ_TOKEN
    )

    evidence = request(f"runs/{EXECUTION_SOURCE}/{run_id}", token=READ_TOKEN)
    assert evidence["contexts_truncated"]
    assert evidence["start"] is None and evidence["result"] is None
    assert [item["invocation_id"] for item in evidence["contexts"]] == [
        event["payload"]["invocation_id"] for event in events[1:]
    ]
    assert [item["event_id"] for item in evidence["contexts"]] == [
        event["event_id"] for event in events[1:]
    ]


if __name__ == "__main__":
    cross_source_origin()
    distinct_revisions()
    recall_search_limit()
    model_invocations()
