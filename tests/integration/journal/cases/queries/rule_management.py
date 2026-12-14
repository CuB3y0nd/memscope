"""Verify independent rule editing, exact approval, and historical check retention."""

import os
from time import monotonic, sleep
from uuid import uuid4

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
    submit,
)

MANAGER = os.environ["MEMSCOPE_TEST_RULE_MANAGER"]
REVIEWER = os.environ["MEMSCOPE_TEST_APPROVER"]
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
    """Prove invalid source can be saved without granting authority to activate it."""
    invalid = save_request(source='criterion x = "😀";\r\n?')
    for token in (READ_TOKEN, REVIEWER):
        request("specifications/drafts", 403, token=token, body=invalid)
        request("specifications/management", 403, token=token)
    stored = request("specifications/drafts", token=MANAGER, body=invalid)
    assert stored["source"] == invalid["source"]
    problem = stored["analysis"]["diagnostic"]
    assert problem["start"] == invalid["source"].encode().index(b"?")
    assert problem["line"] == 2
    assert no_approval(stored)
    assert (
        request("specifications/drafts", token=MANAGER, body=invalid) == stored
    )
    request(
        "specifications/drafts",
        409,
        token=MANAGER,
        body={**invalid, "title": "Changed"},
    )
    request(
        f"specifications/drafts/{stored['draft']['id']}", 403, token=REVIEWER
    )
    request(
        "specifications/approve",
        409,
        token=MANAGER,
        body={**approval(stored), "binding_digest": "0" * 64},
    )
    info = request("specifications/management", token=MANAGER)
    assert stored["draft"] in [row["draft"] for row in info["drafts"]]
    document = {"version": 7, "source": RULE + " " * 70_000}
    checked = request("specifications/check", token=MANAGER, body=document)
    assert checked["version"] == 7 and checked["diagnostic"] is None
    wrong_source = save_request(expected=stored["draft"], mode="selected")
    wrong_source["binding"]["source_id"] = SOURCE_ID
    request("specifications/drafts", 400, token=MANAGER, body=wrong_source)
    reviewed: WireObject = request(
        "specifications/drafts",
        token=MANAGER,
        body=save_request(expected=stored["draft"], mode="selected"),
    )
    assert reviewed["draft"]["revision"] == "2"
    request(
        "specifications/drafts",
        409,
        token=MANAGER,
        body=save_request(expected=stored["draft"], mode="selected"),
    )
    assert no_approval(reviewed)
    return reviewed


def no_approval(draft: WireObject) -> bool:
    """Require the draft path to create no live rule."""
    return (
        draft["approval"] is None
        and request("specifications", token=READ_TOKEN) == []
    )


def main() -> None:
    """Replace one binding at the correct commit boundary and keep old evidence."""
    reviewed = verify_drafts()
    request(
        "specifications/approve", 403, token=REVIEWER, body=approval(reviewed)
    )
    request(
        "specifications/approve",
        409,
        token=MANAGER,
        body={**approval(reviewed), "source_digest": "0" * 64},
    )
    selected = request(
        "specifications/approve", token=MANAGER, body=approval(reviewed)
    )
    assert (
        request(
            "specifications/approve", token=MANAGER, body=approval(reviewed)
        )
        == selected
    )
    old_path = f"specifications/{selected['id']}/{selected['revision']}"
    managed = request(f"{old_path}/binding", token=MANAGER)
    assert managed["binding"]["mode"] == "selected"
    assert "unrelated" not in managed["source"]
    old_subject = record_failure()
    request(
        "checks",
        403,
        token=MANAGER,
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
        token=REVIEWER,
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
            token=MANAGER,
            body=save_request(
                source=managed["source"], replaces=selected, mode="continuous"
            ),
        )
        for _ in range(2)
    ]
    continuous = request(
        "specifications/approve", token=MANAGER, body=approval(proposals[0])
    )
    request(
        "specifications/approve",
        409,
        token=MANAGER,
        body=approval(proposals[1]),
    )
    discarded = proposals[1]["draft"]
    request(
        "specifications/drafts/discard", 403, token=REVIEWER, body=discarded
    )
    request("specifications/drafts/discard", token=MANAGER, body=discarded)
    request(f"specifications/drafts/{discarded['id']}", 404, token=MANAGER)
    request(
        "specifications/approve",
        409,
        token=MANAGER,
        body=approval(proposals[1]),
    )
    assert continuous["revision"] == "2"
    assert [
        item["rule"] for item in request("specifications", token=READ_TOKEN)
    ] == [continuous]
    assert (
        request(old_path, token=READ_TOKEN)["declaration"] == managed["source"]
    )
    assert (
        request(f"checks/{old_check['check_id']}", token=READ_TOKEN)["rule"]
        == selected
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
    request("specifications/revoke", 403, token=REVIEWER, body=continuous)
    request("specifications/revoke", token=MANAGER, body=continuous)
    request("specifications/revoke", token=MANAGER, body=continuous)
    assert not request("specifications", token=READ_TOKEN)
    print(
        "Rule management passed: explicit grants, draft recovery, approval and exact mode boundary."
    )


if __name__ == "__main__":
    main()
