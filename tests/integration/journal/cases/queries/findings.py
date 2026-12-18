"""Exercise the bounded Finding inbox and cross-process invalidation."""

from http.client import HTTPConnection
from urllib.parse import urlsplit

from fixtures.selected_checks import (
    approval_settings,
    check_command,
    check_json,
)
from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    request,
    submit,
)
from transport.mcp import finding_request, rpc

from cases.queries.browser_session import browser_request, next_event
from cases.queries.checks import identity, run_body


def main() -> None:
    """Read retained violations across truncation, then revoke the active approval."""
    before = request("findings", token=READ_TOKEN)
    assert not before["truncated"]
    approval = check_json(
        "approve",
        approval_settings(
            "task_completion",
            EXECUTION_SOURCE,
            basis="The Finding control requires task completion.",
            name="Completes",
        ),
    )
    events = [
        {
            "event_id": identity(),
            "run_id": identity(),
            "payload": {"kind": "task_result", "outcome": "failed"},
        }
        for _ in range(33)
    ]
    submit(events[:32], EXECUTION_TOKEN)
    submit(events[32:], EXECUTION_TOKEN)
    _, header = browser_request(
        "POST", "/v1/session", 200, origin=BASE_URL, data={"token": READ_TOKEN}
    )
    assert header is not None
    cookie = header.split(";", maxsplit=1)[0]
    url = urlsplit(BASE_URL)
    connection = HTTPConnection(url.hostname or "", url.port, timeout=8)
    try:
        connection.request("GET", "/v1/updates", headers={"Cookie": cookie})
        with connection.getresponse() as stream:
            assert stream.status == 200
            ids = [
                check_json(
                    "run",
                    run_body(
                        approval,
                        {
                            "source_id": EXECUTION_SOURCE,
                            "event_id": event["event_id"],
                        },
                    ),
                )["check_id"]
                for event in events
            ]
            assert next_event(stream) == "changed"
            inbox = request("findings", token=READ_TOKEN)
            assert inbox["truncated"] is True
            assert [item["check_id"] for item in inbox["findings"]] == list(
                reversed(ids[1:])
            )
    finally:
        connection.close()
    newest = inbox["findings"][0]
    assert newest.pop("summary") is None
    path = f"findings/{newest['id']}/{newest['revision']}"
    use_path = f"{path}/memory-use"
    assert request(use_path, token=READ_TOKEN) is None
    request(use_path, 401, token=EXECUTION_TOKEN)
    evidence_path = f"{path}/evidence"
    assert request(evidence_path, token=READ_TOKEN) is None
    request(evidence_path, 401, token=EXECUTION_TOKEN)
    lookup = finding_request(newest["id"], newest["revision"])
    result = rpc("tools/call", lookup)["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == request(path, token=READ_TOKEN)
    assert result["structuredContent"]["current"] is True
    assert result["content"] == []
    for token in (None, EXECUTION_TOKEN, "invalid"):
        rpc("tools/call", lookup, token=token, status=401)

    older = inbox["findings"][1]
    request(
        f"findings/{newest['id']}/{older['revision']}/evidence",
        404,
        token=READ_TOKEN,
    )
    request(
        f"findings/{newest['id']}/{older['revision']}/memory-use",
        404,
        token=READ_TOKEN,
    )
    mismatched = finding_request(newest["id"], older["revision"])
    missing = rpc("tools/call", mismatched)["result"]
    assert missing["isError"] is True
    assert missing["structuredContent"] == {"error": "not_found"}
    invalid = {"name": "get_finding", "arguments": {"id": newest["id"]}}
    rejected = rpc("tools/call", invalid)
    assert "error" in rejected or rejected["result"]["isError"] is True

    revoked = check_command(
        "revoke",
        "--approval-id",
        approval["id"],
        "--revision",
        approval["revision"],
    )
    assert revoked.returncode == 0, revoked.stderr
    assert request("findings", token=READ_TOKEN) == before
    historical = request(path, token=READ_TOKEN)
    assert historical == {
        "finding": newest,
        "current": False,
        "explanation": None,
    }
    result = rpc("tools/call", lookup)["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == historical
    print(
        "Finding inbox passed: committed updates, bounded listing and historical revocation."
    )


if __name__ == "__main__":
    main()
