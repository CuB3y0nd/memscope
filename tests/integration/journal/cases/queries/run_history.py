"""Verify that historical task reads preserve the Journal's knowledge boundary."""

import uuid
from urllib.parse import urlencode

from fixtures.task_capture import capture_report, record_task_starts
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    captured_version,
    request,
    submit,
)
from transport.mcp import inspect_request, rpc


def read_run(
    run_id: str, through: str | None = None
) -> tuple[WireObject, WireObject]:
    """Read the task and its MCP metadata through the same authorized cut."""
    path = f"runs/{EXECUTION_SOURCE}/{run_id}"
    reference: WireObject = {"kind": "run", "run_id": run_id}
    if through is not None:
        path += f"?{urlencode({'through': through})}"
        reference["through"] = through
    http: WireObject = request(path, token=READ_TOKEN)
    tool = rpc("tools/call", inspect_request(reference))["result"]
    assert tool["isError"] is False
    mcp: WireObject = tool["structuredContent"]
    assert mcp["coverage"] == http["coverage"]
    return http, mcp


def verify_boundary_errors(run_id: str, before_start: str) -> None:
    """Reject malformed and future cuts without revealing a later task."""
    path = f"runs/{EXECUTION_SOURCE}/{run_id}"
    ref = {"kind": "run", "run_id": run_id}
    assert request(f"{path}?through={before_start}", 404, token=READ_TOKEN) == {
        "error": "not_found"
    }
    absent = rpc(
        "tools/call", inspect_request({**ref, "through": before_start})
    )["result"]
    assert absent["isError"] is True
    assert absent["structuredContent"] == {"error": "not_found"}

    future = "9223372036854775807"
    assert request(f"{path}?through={future}", 400, token=READ_TOKEN) == {
        "error": "invalid_evidence_request"
    }
    invalid_cut = rpc(
        "tools/call", inspect_request({**ref, "through": future})
    )["result"]
    assert invalid_cut["isError"] is True
    assert invalid_cut["structuredContent"] == {
        "error": "invalid_evidence_request"
    }
    for value in ("", "01", "+1", "-1", " 1", "9223372036854775808"):
        query = urlencode({"through": value})
        assert request(f"{path}?{query}", 400, token=READ_TOKEN) == {
            "error": "invalid_page_query"
        }
        rejected = rpc("tools/call", inspect_request({**ref, "through": value}))
        result = rejected["result"]
        assert result["isError"] is True
        assert result.get("structuredContent") is None
    assert request(
        f"{path}?through={before_start}", 401, token=INGEST_TOKEN
    ) == {"error": "unauthorized"}
    rpc(
        "tools/call",
        inspect_request({**ref, "through": before_start}),
        status=401,
        token=INGEST_TOKEN,
    )
    request(
        f"runs/{SOURCE_ID}/{run_id}?through={before_start}",
        404,
        token=READ_TOKEN,
    )


def verify_late_evidence() -> None:
    """Resolve only the task facts and versions visible by each saved receipt."""
    run_id, recall_id, write_id, context_id = (
        str(uuid.uuid4()) for _ in range(4)
    )
    session = "cut-session"
    identity = {"run_id": run_id, "session_id": session}
    text = "The lab stores its calibration weights in the east cabinet."
    native_id = "calibration-weight-storage"

    reported = capture_report(
        str(uuid.uuid4()),
        str(uuid.uuid4()),
        0,
        "acknowledgement_unconfirmed",
        session_id=session,
        run_id=run_id,
    )
    request("events", token=EXECUTION_TOKEN, gaps=[reported])
    before_start: str = request("events?limit=1", token=READ_TOKEN)["through"]
    record_task_starts(session_id=session, run_ids=(run_id,))
    initial, initial_mcp = read_run(run_id)
    assert initial_mcp["start"]["event_id"] == initial["start"]["event_id"]

    context_cut: str = submit(
        [
            {
                **identity,
                "event_id": context_id,
                "payload": {
                    "kind": "context_use",
                    "invocation_id": str(uuid.uuid4()),
                    "fragment": text,
                    "retrieval": {
                        "source_id": SOURCE_ID,
                        "event_id": recall_id,
                        "position": 0,
                        "native_id": native_id,
                    },
                },
            }
        ],
        EXECUTION_TOKEN,
    )[0]["position"]
    recall_cut: str = submit(
        [
            {
                **identity,
                "event_id": recall_id,
                "payload": {
                    "kind": "retrieval",
                    "query": "Where are the calibration weights?",
                    "hits": [
                        {
                            "native_id": native_id,
                            "text": text,
                            "mutation_event_id": write_id,
                        }
                    ],
                },
            }
        ]
    )[0]["position"]
    write_cut: str = submit(
        [
            {
                "event_id": write_id,
                "session_id": "calibration-write-session",
                "payload": {
                    "kind": "mutation",
                    "native_id": native_id,
                    "text": text,
                },
            }
        ]
    )[0]["position"]
    version_id = captured_version(write_id)
    result_id = str(uuid.uuid4())
    result_cut: str = submit(
        [
            {
                **identity,
                "event_id": result_id,
                "payload": {
                    "kind": "task_result",
                    "outcome": "completed",
                    "model": None,
                    "output": {"location": "east cabinet"},
                },
            }
        ],
        EXECUTION_TOKEN,
    )[0]["position"]

    verify_boundary_errors(run_id, before_start)
    assert read_run(run_id, initial["coverage"]["through"]) == (
        initial,
        initial_mcp,
    )

    context, context_mcp = read_run(run_id, context_cut)
    assert context["coverage"]["through"] == context_cut
    assert context["recalls"]["searches"] == context_mcp["recalls"] == []
    assert (
        context["contexts"][0]["event_id"]
        == context_mcp["contexts"][0]["reference"]["event_id"]
        == context_id
    )
    assert (
        context["contexts"][0]["retrieval"]
        is context_mcp["contexts"][0]["retrieval"]
        is None
    )

    at_recall, recall_mcp = read_run(run_id, recall_cut)
    assert (
        at_recall["recalls"]["searches"][0]["event_id"]
        == recall_mcp["recalls"][0]["event_id"]
        == recall_id
    )
    link = {
        "source_id": SOURCE_ID,
        "event_id": recall_id,
        "position": 0,
        "version_id": None,
    }
    assert (
        at_recall["contexts"][0]["retrieval"]
        == recall_mcp["contexts"][0]["retrieval"]
        == link
    )
    assert at_recall["recalls"]["searches"][0]["hits"] == [
        {"native_id": native_id, "text": text, "version_id": None}
    ]

    at_write, write_mcp = read_run(run_id, write_cut)
    assert at_write["result"] is write_mcp["result"] is None
    assert (
        at_write["contexts"][0]["retrieval"]
        == write_mcp["contexts"][0]["retrieval"]
        == {**link, "version_id": version_id}
    )
    assert (
        at_write["recalls"]["searches"][0]["hits"][0]["version_id"]
        == version_id
    )

    latest, latest_mcp = read_run(run_id)
    assert latest["coverage"]["through"] == result_cut
    assert (
        latest["result"]["event_id"]
        == latest_mcp["result"]["reference"]["event_id"]
        == result_id
    )
    assert read_run(run_id, result_cut) == (latest, latest_mcp)
    submit(
        [
            {
                **identity,
                "event_id": str(uuid.uuid4()),
                "payload": {
                    "kind": "context_use",
                    "invocation_id": str(uuid.uuid4()),
                    "fragment": "A later model request.",
                    "retrieval": None,
                },
            }
            for _ in range(8)
        ],
        EXECUTION_TOKEN,
    )
    assert read_run(run_id)[0]["contexts_truncated"] is True
    assert read_run(run_id, result_cut) == (latest, latest_mcp)
    print(
        "Task history passed: late entry references, recall, write and result at exact cuts."
    )


if __name__ == "__main__":
    verify_late_evidence()
