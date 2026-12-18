"""Verify that historical task reads preserve the Journal's knowledge boundary."""

import json
import uuid
from urllib.parse import urlencode

from fixtures.task_capture import capture_report, record_task_starts
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    captured_version,
    context_payload,
    request,
    submit,
)
from transport.mcp import inspect_request, read_run, rpc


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
    for invalid_position in (None, 1):
        invalid_value = rpc(
            "tools/call", inspect_request({**ref, "through": invalid_position})
        )
        assert invalid_value["result"]["isError"] is True
        assert "structuredContent" not in invalid_value["result"]
    assert request(
        f"{path}?through={before_start}", 401, token=INGEST_TOKEN
    ) == {"error": "unauthorized"}
    assert request(f"{path}?through=01", 401, token=INGEST_TOKEN) == {
        "error": "unauthorized"
    }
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
    receipt = {
        **json.loads(
            (
                FIXTURE.parent / "registration" / "revision-scope.json"
            ).read_text()
        ),
        "position": "34",
    }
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
                "payload": context_payload(
                    text,
                    {
                        "source_id": SOURCE_ID,
                        "event_id": recall_id,
                        "position": 0,
                        "native_id": native_id,
                    },
                ),
            }
        ],
        EXECUTION_TOKEN,
    )[0]["position"]
    recall_cut: str = submit(
        [
            {
                **identity,
                "event_id": recall_id,
                "operation_id": str(uuid.uuid4()),
                "payload": {
                    "kind": "retrieval",
                    "query": "Where are the calibration weights?",
                    "hits": [
                        {
                            "native_id": native_id,
                            "text": text,
                            "native_revision": receipt,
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
                "operation_id": str(uuid.uuid4()),
                "session_id": "calibration-write-session",
                "payload": {
                    "kind": "mutation",
                    "change": "write",
                    "native_write": receipt,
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
        context["contexts"][0]["memories"][0]["sources"][0]
        is context_mcp["contexts"][0]["origins"][0][0]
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
        at_recall["contexts"][0]["memories"][0]["sources"][0]
        == recall_mcp["contexts"][0]["origins"][0][0]
        == link
    )
    assert at_recall["recalls"]["searches"][0]["hits"] == [
        {"native_id": native_id, "text": text, "version_id": None}
    ]

    at_write, write_mcp = read_run(run_id, write_cut)
    assert at_write["result"] is write_mcp["result"] is None
    assert (
        at_write["contexts"][0]["memories"][0]["sources"][0]
        == write_mcp["contexts"][0]["origins"][0][0]
        == {**link, "version_id": version_id}
    )
    assert (
        at_write["recalls"]["searches"][0]["hits"][0]["version_id"]
        == version_id
    )

    latest, latest_mcp = read_run(run_id)
    assert (
        request(
            f"runs/{EXECUTION_SOURCE}/{run_id}?client_context=investigation",
            token=READ_TOKEN,
        )
        == latest
    )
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
                "payload": context_payload("A later model request."),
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
