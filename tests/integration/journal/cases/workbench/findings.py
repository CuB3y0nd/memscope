"""Exercise the bounded Finding inbox and cross-process invalidation."""

from datetime import datetime
from http.client import HTTPConnection
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fixtures.selected_checks import (
    approval_settings,
    check,
    check_command,
)
from fixtures.subjects import identity, run_body
from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    request,
    submit,
)
from transport.mcp import finding_request, rpc
from transport.session import browser_request, next_event


def main() -> None:
    """Read retained violations across truncation, then revoke the active approval."""
    before = request("findings", token=READ_TOKEN)
    assert not before["truncated"]
    overview_path = "overview?zone=Asia%2FShanghai&days=7"
    initial = request(overview_path, token=READ_TOKEN)
    approval = check(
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
                check(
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
    private = check(
        "approve",
        approval_settings("task_completion", EXECUTION_SOURCE, private=True),
    )
    hidden = check(
        "run",
        run_body(
            private,
            {"source_id": EXECUTION_SOURCE, "event_id": events[0]["event_id"]},
        ),
    )["check_id"]
    subject = {"source_id": EXECUTION_SOURCE, "event_id": events[0]["event_id"]}
    uncertain = check(
        "approve", approval_settings("task_behavior", EXECUTION_SOURCE)
    )
    registration = check("run", run_body(uncertain, subject))
    uncertain_receipt = check("read", registration["check_id"])
    assert uncertain_receipt["outcome"] == "inconclusive"
    hidden_uncertain = check(
        "approve",
        approval_settings("task_behavior", EXECUTION_SOURCE, private=True),
    )
    registration = check("run", run_body(hidden_uncertain, subject))
    hidden_receipt = check("read", registration["check_id"])
    assert hidden_receipt["outcome"] == "inconclusive"

    triage = "findings/inbox"
    request(triage, 401, token=EXECUTION_TOKEN)
    work = request(triage, token=READ_TOKEN)
    assert work["items"][0]["check"] == uncertain_receipt
    assert work["items"][0]["kind"] == "inconclusive"
    cursor = work["next"]
    assert cursor is not None
    older_work = request(f"{triage}?after={cursor}", token=READ_TOKEN)
    first = {
        row["entry"]["check_id"]
        for row in work["items"]
        if row["kind"] == "violation"
    }
    older = {
        row["entry"]["check_id"]
        for row in older_work["items"]
        if row["kind"] == "violation"
    }
    assert not first & older
    assert set(ids) <= first | older
    assert hidden not in first | older
    assert hidden_receipt["check_id"] not in {
        row["check"]["check_id"]
        for row in work["items"] + older_work["items"]
        if row["kind"] == "inconclusive"
    }
    overview = request(overview_path, token=READ_TOKEN)
    assert int(overview["open_findings"]) == int(initial["open_findings"]) + 33
    assert len(overview["priority"]) == 5
    assert len(overview["days"]) == 7
    assert sum(int(row["violated"]) for row in overview["days"]) == 33 + sum(
        int(row["violated"]) for row in initial["days"]
    )
    request(overview_path, 401, token=EXECUTION_TOKEN)
    assert (
        len(request("overview?zone=UTC&days=30", token=READ_TOKEN)["days"])
        == 30
    )
    check_date = datetime.fromisoformat(
        request(f"checks/{ids[-1]}", token=READ_TOKEN)["checked_at"]
    )
    date = check_date.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
    checks_path = f"overview/checks?zone=Asia%2FShanghai&day={date}"
    request(checks_path, 401, token=EXECUTION_TOKEN)
    page = request(checks_path, token=READ_TOKEN)
    assert [row["id"] for row in page["checks"][:2]] == [
        uncertain_receipt["check_id"],
        ids[-1],
    ]
    assert page["next"] is not None
    following = request(f"{checks_path}&after={page['next']}", token=READ_TOKEN)
    first_ids = {row["id"] for row in page["checks"]}
    older_ids = {row["id"] for row in following["checks"]}
    assert not first_ids & older_ids
    assert hidden not in first_ids | older_ids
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
        approval,
    )
    assert revoked.returncode == 0, revoked.stderr
    assert check_command("revoke", uncertain).returncode == 0
    assert all(
        row.get("check") != uncertain_receipt
        for row in request(triage, token=READ_TOKEN)["items"]
    )
    assert request("findings", token=READ_TOKEN) == before
    assert (
        request(overview_path, token=READ_TOKEN)["open_findings"]
        == initial["open_findings"]
    )
    historical = request(path, token=READ_TOKEN)
    assert historical == {
        "finding": newest,
        "current": False,
        "explanation": None,
        "repair_attempts": [],
    }
    result = rpc("tools/call", lookup)["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == historical
    print(
        "Finding inbox passed: committed updates, bounded listing and historical revocation."
    )


if __name__ == "__main__":
    main()
