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
    request,
)


def cross_source_origin() -> None:
    """Resolve late recall evidence within the task and its registered sources."""
    _, recall, _ = json.loads(FIXTURE.read_text())["events"]
    context = json.loads(
        FIXTURE.with_name("run-observations.json").read_text()
    )["events"][0]
    context["event_id"] = str(uuid.uuid4())
    recall["event_id"] = context["event_id"]
    recall["payload"]["hits"][0]["mutation_event_id"] = None
    context["payload"]["run_id"] = str(uuid.uuid4())
    recall["payload"]["run_id"] = context["payload"]["run_id"]
    context["payload"]["retrieval"].update(
        source_id=SOURCE_ID, event_id=recall["event_id"]
    )
    path = f"runs/{EXECUTION_SOURCE}/{context['payload']['run_id']}"

    request("events", 401, token=INGEST_TOKEN, events=[context])
    request("events", 401, token=EXECUTION_TOKEN, events=[recall])
    request("events", 401, token=EXECUTION_TOKEN, events=[context, recall])
    request(path, 404, token=READ_TOKEN)
    request("events", token=EXECUTION_TOKEN, events=[context])
    request(path, 401, token=EXECUTION_TOKEN)
    assert request(path, token=READ_TOKEN)["context"]["retrieval"] is None
    request("events", token=INGEST_TOKEN, events=[recall])
    link = request(path, token=READ_TOKEN)["context"]["retrieval"]
    assert link == {
        "source_id": SOURCE_ID,
        "event_id": recall["event_id"],
        "position": 0,
        "version_id": None,
    }
    assert (
        request(
            f"events/{EXECUTION_SOURCE}/{context['event_id']}?include_runs=true",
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
        hit["event_id"] = str(uuid.uuid4())
        claim["payload"]["retrieval"]["event_id"] = hit["event_id"]
        claim["payload"]["run_id"] = hit["payload"]["run_id"] = str(
            uuid.uuid4()
        )
        if case == "different-task":
            hit["payload"]["run_id"] = recall["payload"]["run_id"]
        elif case == "different-session":
            hit["session_id"] = "different-session"
        elif case == "unregistered-source":
            claim["payload"]["retrieval"]["source_id"] = "other-target"
        else:
            claim["payload"]["retrieval"]["source_id"] = EXECUTION_SOURCE
            claim["payload"]["retrieval"]["event_id"] = context["event_id"]
        request("events", token=INGEST_TOKEN, events=[hit])
        request("events", token=EXECUTION_TOKEN, events=[claim])
        observed = request(
            f"runs/{EXECUTION_SOURCE}/{claim['payload']['run_id']}",
            token=READ_TOKEN,
        )
        assert observed["context"]["retrieval"] is None, case
        searches = observed["recalls"]["searches"]
        if case in ("different-task", "different-session"):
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
    _, template, _ = json.loads(FIXTURE.read_text())["events"]
    run = str(uuid.uuid4())
    session = "bounded-recall-session"
    result = {
        "event_id": str(uuid.uuid4()),
        "session_id": session,
        "payload": {
            "kind": "task_result",
            "run_id": run,
            "outcome": "completed",
            "model": None,
            "output": None,
        },
    }
    searches = [
        {
            "event_id": str(uuid.uuid4()),
            "session_id": session,
            "payload": {**template["payload"], "run_id": run, "hits": []},
        }
        for _ in range(6)
    ]
    different_session = {
        **searches[-1],
        "event_id": str(uuid.uuid4()),
        "session_id": "different-session",
    }
    request("events", token=INGEST_TOKEN, events=[*searches, different_session])
    path = f"runs/{EXECUTION_SOURCE}/{run}"
    request(path, 404, token=READ_TOKEN)
    request("events", token=EXECUTION_TOKEN, events=[result])
    evidence = request(path, token=READ_TOKEN)
    assert evidence["context"] is None
    assert evidence["recalls"]["truncated"] is True
    assert [item["event_id"] for item in evidence["recalls"]["searches"]] == [
        event["event_id"] for event in reversed(searches[1:])
    ]


if __name__ == "__main__":
    cross_source_origin()
    recall_search_limit()
