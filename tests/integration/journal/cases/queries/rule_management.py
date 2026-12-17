"""Verify independent rule editing, exact approval, and historical check retention."""

from time import monotonic, sleep
from uuid import uuid4

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
    submit,
)

RULE = """criterion unrelated = "This belongs to another rule.";

rule completes {
    on TaskResult as event;
    require event.payload.outcome == TaskOutcome.Completed;
}
"""


def save_request(
    *,
    source: str = RULE,
    expected: WireObject | None = None,
    replaces: WireObject | None = None,
    mode: str | None = None,
) -> WireObject:
    """Prepare a draft body with an optional explicit binding proposal."""
    return {
        "request_id": str(uuid4()),
        "expected": expected,
        "replaces": replaces,
        "title": "Completion control",
        "source": source,
        "binding": None
        if mode is None
        else {
            "declaration": "completes",
            "source_id": EXECUTION_SOURCE,
            "basis": "A completed task is required by this controlled test.",
            "mode": mode,
            "attestation_allowed": False,
            "empty_reference_allowed": False,
            "fact_supply_verified": False,
        },
    }


def approval(proposal: WireObject) -> WireObject:
    """Identify exactly the source and binding reviewed for activation."""
    return {
        "draft": proposal["draft"],
        "replaces": proposal["replaces"],
        "source_digest": proposal["analysis"]["digest"],
        "binding_digest": proposal["binding_digest"],
    }


def record_failure() -> WireObject:
    """Commit an actual failed task observation to the disposable Journal."""
    event_id = str(uuid4())
    submit(
        [
            {
                "event_id": event_id,
                "run_id": str(uuid4()),
                "payload": {"kind": "task_result", "outcome": "failed"},
            }
        ],
        EXECUTION_TOKEN,
    )
    return {"event_id": event_id, "source_id": EXECUTION_SOURCE}


def verify_drafts() -> WireObject:
    """Verify the operator can save invalid source while approval still requires valid code."""
    invalid = save_request(source='criterion x = "😀";\r\n?')
    for token in (INGEST_TOKEN, EXECUTION_TOKEN):
        request("specifications/drafts", 403, token=token, body=invalid)
        request("specifications/management", 403, token=token)
    stored = request("specifications/drafts", token=READ_TOKEN, body=invalid)
    assert stored["source"] == invalid["source"]
    problem = stored["analysis"]["diagnostic"]
    assert problem["start"] == invalid["source"].encode().index(b"?")
    assert problem["line"] == 2
    assert no_approval(stored)
    assert (
        request("specifications/drafts", token=READ_TOKEN, body=invalid)
        == stored
    )
    request(
        "specifications/drafts",
        409,
        token=READ_TOKEN,
        body={**invalid, "title": "Changed"},
    )
    request(
        f"specifications/drafts/{stored['draft']['id']}",
        403,
        token=EXECUTION_TOKEN,
    )
    request(
        "specifications/approve",
        409,
        token=READ_TOKEN,
        body={**approval(stored), "binding_digest": "0" * 64},
    )
    info = request("specifications/management", token=READ_TOKEN)
    assert stored["draft"] in [row["draft"] for row in info["drafts"]]
    document = {"version": 7, "source": RULE + " " * 70_000}
    checked = request("specifications/check", token=READ_TOKEN, body=document)
    assert checked["version"] == 7 and checked["diagnostic"] is None
    wrong_source = save_request(expected=stored["draft"], mode="selected")
    wrong_source["binding"]["source_id"] = SOURCE_ID
    request("specifications/drafts", 400, token=READ_TOKEN, body=wrong_source)
    reviewed: WireObject = request(
        "specifications/drafts",
        token=READ_TOKEN,
        body=save_request(expected=stored["draft"], mode="selected"),
    )
    assert reviewed["draft"]["revision"] == "2"
    request(
        "specifications/drafts",
        409,
        token=READ_TOKEN,
        body=save_request(expected=stored["draft"], mode="selected"),
    )
    assert no_approval(reviewed)
    return reviewed


def no_approval(draft: WireObject) -> bool:
    """Require the draft path to create no live rule."""
    return (
        draft["approval"] is None
        and request("checks/approvals", token=READ_TOKEN) == []
    )


def main() -> None:
    """Replace one binding at the correct commit boundary and keep old evidence."""
    reviewed = verify_drafts()
    request(
        "specifications/approve",
        403,
        token=EXECUTION_TOKEN,
        body=approval(reviewed),
    )
    request(
        "specifications/approve",
        409,
        token=READ_TOKEN,
        body={**approval(reviewed), "source_digest": "0" * 64},
    )
    selected = request(
        "specifications/approve", token=READ_TOKEN, body=approval(reviewed)
    )
    assert (
        request(
            "specifications/approve", token=READ_TOKEN, body=approval(reviewed)
        )
        == selected
    )
    old_path = f"checks/approvals/{selected['id']}/{selected['revision']}"
    managed = request(
        f"specifications/{selected['id']}/{selected['revision']}/binding",
        token=READ_TOKEN,
    )
    assert managed["binding"]["mode"] == "selected"
    assert "unrelated" not in managed["source"]
    old_subject = record_failure()
    request(
        "checks",
        403,
        token=EXECUTION_TOKEN,
        body={
            "rule": selected,
            "subject": old_subject,
            "expected_input": None,
            "request_id": str(uuid4()),
        },
    )
    old_check = request(
        "checks",
        202,
        token=READ_TOKEN,
        body={
            "rule": selected,
            "subject": old_subject,
            "expected_input": None,
            "request_id": str(uuid4()),
        },
    )
    proposals = [
        request(
            "specifications/drafts",
            token=READ_TOKEN,
            body=save_request(
                source=managed["source"], replaces=selected, mode="continuous"
            ),
        )
        for _ in range(2)
    ]
    continuous = request(
        "specifications/approve", token=READ_TOKEN, body=approval(proposals[0])
    )
    request(
        "specifications/approve",
        409,
        token=READ_TOKEN,
        body=approval(proposals[1]),
    )
    discarded = proposals[1]["draft"]
    request(
        "specifications/drafts/discard",
        403,
        token=EXECUTION_TOKEN,
        body=discarded,
    )
    request("specifications/drafts/discard", token=READ_TOKEN, body=discarded)
    request(f"specifications/drafts/{discarded['id']}", 404, token=READ_TOKEN)
    request(
        "specifications/approve",
        409,
        token=READ_TOKEN,
        body=approval(proposals[1]),
    )
    assert continuous["revision"] == "2"
    assert [
        item["rule"] for item in request("checks/approvals", token=READ_TOKEN)
    ] == [continuous]
    assert (
        request(old_path, token=READ_TOKEN)["declaration"] == managed["source"]
    )
    assert (
        request(f"checks/{old_check['check_id']}", token=READ_TOKEN)["rule"]
        == selected
    )
    old_selection = {"rule": selected, "subject": old_subject}
    prepared = request("checks/prepare", token=READ_TOKEN, body=old_selection)
    assert prepared["can_run"] is False
    assert prepared["registration"]["check_id"] == old_check["check_id"]
    request(
        "checks",
        409,
        token=READ_TOKEN,
        body={
            **old_selection,
            "expected_input": None,
            "request_id": str(uuid4()),
        },
    )
    new_subject = record_failure()
    deadline = monotonic() + 6
    while True:
        findings = request("findings", token=READ_TOKEN)["findings"]
        automatic = [
            item["subject"] for item in findings if item["rule"] == continuous
        ]
        if automatic or monotonic() >= deadline:
            break
        sleep(0.1)
    assert automatic == [new_subject]
    request(
        "checks/approvals/revoke", 403, token=EXECUTION_TOKEN, body=continuous
    )
    request("checks/approvals/revoke", token=READ_TOKEN, body=continuous)
    request("checks/approvals/revoke", token=READ_TOKEN, body=continuous)
    assert not request("checks/approvals", token=READ_TOKEN)
    print(
        "Rule management passed: operator authorization, draft recovery, approval and exact mode boundary."
    )


if __name__ == "__main__":
    main()
