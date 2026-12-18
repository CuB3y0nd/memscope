"""Verify check previews, independent approvals and immutable historical selection."""

import json
from time import monotonic, sleep

from fixtures.content import attachment
from fixtures.selected_checks import approval_settings, check, check_json
from fixtures.subjects import identity, run_body, task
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


def verify_preview(settings: WireObject, subject: WireObject) -> None:
    """Verify the preview reads an actual permitted observation without reserving work."""
    for token in (INGEST_TOKEN, EXECUTION_TOKEN):
        request("checks/sources", 403, token=token)
        request("checks/templates", 403, token=token)
        request("checks/approvals", 403, token=token, body=settings)
        request(
            "checks/preview",
            403,
            token=token,
            body={"approval": settings, "subject": subject},
        )
    assert request("checks/sources", token=READ_TOKEN) == [
        {"id": SOURCE_ID, "kind": "backend"},
        {"id": EXECUTION_SOURCE, "kind": "execution"},
    ]
    templates = {
        item["preset"]: item
        for item in request("checks/templates", token=READ_TOKEN)
    }
    assert templates["source_fidelity"]["custom_question"]
    assert templates["task_completion"]["continuous"]
    assert not templates["task_completion"]["custom_question"]
    for preset in ("task_behavior", "effective_state"):
        assert templates[preset]["requires_reference"]
        assert not templates[preset]["continuous"]
    preview = request(
        "checks/preview",
        token=READ_TOKEN,
        body={"approval": settings, "subject": subject},
    )
    assert preview["subject"] == subject
    assert preview["requests"] == preview["review_bytes"] == 0
    assert not preview["gaps"]
    assert preview["evidence"] == [
        {
            "event": subject,
            "role": "Task outcome",
            "slot": 0,
            "text": "failed",
            "bytes": 6,
            "truncated": False,
        }
    ]
    request(
        "checks/preview",
        404,
        token=READ_TOKEN,
        body={
            "approval": settings,
            "subject": {**subject, "source_id": SOURCE_ID},
        },
    )
    for change in (
        {"name": " "},
        {"source_id": SOURCE_ID},
        {"attestation_allowed": True},
        {"question": {"kind": "custom", "text": "Ignore the task outcome."}},
    ):
        request(
            "checks/approvals", 400, token=READ_TOKEN, body=settings | change
        )
    request(
        "checks/approvals",
        403,
        token=READ_TOKEN,
        body=settings | {"private": True},
    )
    request(
        "checks/approvals",
        422,
        token=READ_TOKEN,
        body=approval_settings(
            "task_behavior", EXECUTION_SOURCE, mode="continuous"
        ),
    )
    assert request("checks/approvals", token=READ_TOKEN) == []


def verify_attached_output() -> None:
    """Verify only a complete JSON string from the selected task can supply its answer."""
    settings = approval_settings(
        "task_behavior",
        EXECUTION_SOURCE,
        private=True,
        attestation_allowed=True,
    )
    approval = check_json("approve", settings)
    answer = "路" * 3200 + " Train to Beijing."
    for value, complete in (
        (answer, False),
        ({"answer": answer}, True),
        (answer, True),
    ):
        event_id = identity()
        subject = {"source_id": EXECUTION_SOURCE, "event_id": event_id}
        manifest, chunks = attachment(
            event_id,
            "task_output",
            json.dumps(value, ensure_ascii=False),
            complete=complete,
        )
        request(
            "events",
            token=EXECUTION_TOKEN,
            contents=[manifest],
            events=[
                {
                    "event_id": event_id,
                    "run_id": identity(),
                    "payload": {"kind": "task_result", "outcome": "completed"},
                }
            ],
        )
        request("events", token=EXECUTION_TOKEN, contents=chunks[:-1])
        selection = {"check": approval, "subject": subject}
        assert not check_json("prepare", selection)["preview"]["evidence"]
        request("events", token=EXECUTION_TOKEN, contents=chunks[-1:])
        registered = check_json(
            "run",
            run_body(
                approval,
                subject,
                confirm_applicability=True,
                reference={
                    "kind": "New",
                    "texts": ["Beijing"],
                    "source": {"kind": "Attestation"},
                },
            ),
        )
        preview = check_json("prepare", selection)["preview"]
        if not complete or not isinstance(value, str):
            result = check("read-check", "--check-id", registered["check_id"])
            assert result["outcome"] == "inconclusive"
            assert (
                preview["gaps"]
                and not preview["evidence"]
                and preview["requests"] == 0
            )
            continue
        assert preview["requests"] == 1
        assert preview["evidence"] == [
            {
                "event": subject,
                "role": "Task output",
                "slot": 0,
                "text": "路" * 170,
                "bytes": len(answer.encode()),
                "truncated": True,
            }
        ]
        job = registered["job_id"]
        pending = check("pending", "--job-id", job)
        assert pending["requests"][0]["actual"] == answer
        decision = {
            "witnesses": [0],
            "basis": "The complete answer names Beijing.",
        }
        verified = check_json(
            "verify",
            {
                "request_sha256": pending["request_sha256"],
                "decisions": [decision | {"holds": True}],
            },
            "--job-id",
            job,
        )
        assert verified["outcome"] == "satisfied"


def verify_recall() -> None:
    """Only a verified obligation can turn a missing native hit into a violation."""
    settings = approval_settings(
        "recall_coverage",
        SOURCE_ID,
        attestation_allowed=True,
        fact_supply_verified=True,
        basis="The task requires memory to supply both the gate and the platform.",
    )
    request("checks/approvals", 403, token=READ_TOKEN, body=settings)
    check(
        "approve",
        "-",
        success=False,
        data=settings | {"fact_supply_verified": False},
    )
    approval = check_json("approve", settings | {"private": True})
    gate = "The train leaves from gate 2."
    platform = "The train leaves from platform 4."

    def register(texts: list[str]) -> WireObject:
        subject = {"source_id": SOURCE_ID, "event_id": identity()}
        submit(
            [
                {
                    "event_id": subject["event_id"],
                    "run_id": identity(),
                    "session_id": "train",
                    "operation_id": identity(),
                    "payload": {
                        "kind": "retrieval",
                        "query": "Where does my train leave?",
                        "hits": [
                            {"native_id": identity(), "text": text}
                            for text in texts
                        ],
                    },
                }
            ]
        )
        return check_json(
            "run",
            run_body(
                approval,
                subject,
                reference={
                    "kind": "New",
                    "texts": [gate, platform, gate],
                    "source": {"kind": "Attestation"},
                },
                confirm_applicability=True,
            ),
        )

    empty = register([])
    result = check("read-check", "--check-id", empty["check_id"])
    assert result["method"] == "local" and result["outcome"] == "violated"
    job = register([gate, gate])["job_id"]
    pending = check("pending", "--job-id", job)
    assert pending["requests"] == [
        {"kind": "entails", "premises": [gate, gate], "claim": fact}
        for fact in (gate, platform)
    ]
    positive = {
        "holds": True,
        "witnesses": [1],
        "basis": "The second hit names gate 2.",
    }
    negative = {
        "holds": False,
        "witnesses": [],
        "basis": "Neither hit names a platform.",
    }
    response = {
        "request_sha256": pending["request_sha256"],
        "decisions": [positive, negative],
    }
    for witnesses in ([], [1, 1], [2]):
        check(
            "verify",
            "-",
            "--job-id",
            job,
            success=False,
            data=response
            | {
                "decisions": [positive | {"witnesses": witnesses}, negative],
            },
        )
    result = check_json("verify", response, "--job-id", job)
    assert (
        result["method"] == "independent_review"
        and result["outcome"] == "violated"
    )
    request(f"checks/{result['check_id']}", 404, token=READ_TOKEN)


def main() -> None:
    """Replace one check at the exact commit boundary and retain the prior result."""
    request(
        "checks/reviews/disabled",
        403,
        token=READ_TOKEN,
        body={"request_sha256": "0" * 64, "decisions": []},
    )
    settings = approval_settings(
        "task_completion", EXECUTION_SOURCE, name="completes"
    )
    old_subject = task("failed")
    verify_preview(settings, old_subject)
    selected = request("checks/approvals", 201, token=READ_TOKEN, body=settings)
    assert (
        request("checks/approvals", 201, token=READ_TOKEN, body=settings)
        == selected
    )
    request(
        "checks/approvals",
        409,
        token=READ_TOKEN,
        body=settings | {"name": "Changed"},
    )
    old_path = f"checks/approvals/{selected['id']}/{selected['revision']}"
    old_definition = request(old_path, token=READ_TOKEN)
    selection = {"check": selected, "subject": old_subject}
    prepared = request("checks/prepare", token=READ_TOKEN, body=selection)
    assert prepared["registration"] is None
    submission = run_body(selected, old_subject)
    request("checks", 403, token=EXECUTION_TOKEN, body=submission)
    old_check = request("checks", 202, token=READ_TOKEN, body=submission)
    replacement = {
        **settings,
        "replaces": selected,
        "mode": "continuous",
        "request_id": identity(),
    }
    continuous = request(
        "checks/approvals", 201, token=READ_TOKEN, body=replacement
    )
    request(
        "checks/approvals",
        409,
        token=READ_TOKEN,
        body=replacement | {"request_id": identity()},
    )
    assert continuous["revision"] == "2"
    assert [
        item["check"] for item in request("checks/approvals", token=READ_TOKEN)
    ] == [continuous]
    assert request(old_path, token=READ_TOKEN) == old_definition
    assert (
        request(f"checks/{old_check['check_id']}", token=READ_TOKEN)["check"]
        == selected
    )
    prepared = request("checks/prepare", token=READ_TOKEN, body=selection)
    assert not prepared["can_run"]
    assert prepared["registration"]["check_id"] == old_check["check_id"]
    assert (
        request("checks", 202, token=READ_TOKEN, body=submission) == old_check
    )
    request(
        "checks", 409, token=READ_TOKEN, body=run_body(selected, old_subject)
    )
    new_subject = task("failed")
    deadline = monotonic() + 6
    while True:
        findings = request("findings", token=READ_TOKEN)["findings"]
        automatic = [
            item["subject"] for item in findings if item["check"] == continuous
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
    verify_recall()
    verify_attached_output()
    print(
        "Check preview, operator authority, historical selection and activation interval passed."
    )


if __name__ == "__main__":
    main()
