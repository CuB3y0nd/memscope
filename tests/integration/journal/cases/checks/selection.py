"""Verify shared Selected checks, independent references and exact read authority."""

import os
from pathlib import Path

from fixtures.selected_checks import approval_settings, check, check_json
from fixtures.subjects import identity, read_result, run_body, task
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    WireObject,
    request,
)

from cases.checks.planned import check_planned_task


def check_termination(approval: WireObject) -> None:
    """Static outcomes retain their exact observed subject and current grants."""
    request("findings", 401, token=EXECUTION_TOKEN)
    initial = request("findings", token=READ_TOKEN)
    for native, expectation in [
        ("completed", "satisfied"),
        ("failed", "violated"),
    ]:
        event = task(native)
        body = run_body(approval, event)
        prepared = request(
            "checks/prepare",
            body={"check": approval, "subject": event},
            token=READ_TOKEN,
        )
        assert (
            prepared["registration"] is None
            and not prepared["check"]["requires_reference"]
        )
        assert prepared["can_run"]
        request("checks", 403, body=body, token=EXECUTION_TOKEN)
        registered = request("checks", 202, body=body, token=READ_TOKEN)
        checked = read_result(registered)
        assert checked["outcome"] == expectation and checked["subject"] == event
        assert checked["method"] == "local" and checked["method_version"] == 1
        assert registered == request("checks", 202, body=body, token=READ_TOKEN)
        request(f"checks/{checked['check_id']}", 401, token=EXECUTION_TOKEN)
        inbox = request("findings", token=READ_TOKEN)
        if expectation == "satisfied":
            assert inbox == initial
        else:
            finding = inbox["findings"][0]
            assert inbox["findings"][1:] == initial["findings"]
            assert finding["check_id"] == checked["check_id"]
            assert finding["summary"] is None
            assert finding["subject"] == event
            assert finding["through"] == checked["through"]
            path = f"findings/{finding['id']}/{finding['revision']}"
            assert request(path, token=READ_TOKEN) == {
                "finding": {
                    key: value
                    for key, value in finding.items()
                    if key != "summary"
                },
                "current": True,
                "explanation": None,
            }
            request(path, 401, token=EXECUTION_TOKEN)
            request(f"findings/{finding['id']}/999", 404, token=READ_TOKEN)
        preview = os.environ.get("MEMSCOPE_TEST_CHECK_FILE")
        if preview and expectation == "satisfied":
            Path(preview).write_text(checked["check_id"], encoding="utf-8")


def check_reference(approval: WireObject) -> None:
    """An approval is explicit, atomic, deduplicated and corrected by revision."""
    event = task(output="Located in Everton.")
    key = {"check": approval, "subject": event}
    first = request("checks/prepare", body=key, token=READ_TOKEN)
    assert first["registration"] is None and first["current"] is None
    assert first["can_run"] and first["check"]["requires_reference"]
    proposed = {
        "kind": "New",
        "texts": ["Everton.\nUse the current location.", "Everton."],
        "source": {"kind": "Attestation"},
    }
    body = run_body(approval, event, reference=proposed)
    request("checks", 403, body=body, token=EXECUTION_TOKEN)
    request("checks", 400, body=body, token=READ_TOKEN)
    assert request("checks/prepare", body=key, token=READ_TOKEN) == first
    body["confirm_applicability"] = True
    reg = request("checks", 202, body=body, token=READ_TOKEN)
    assert reg["status"] == "pending" and reg["check_id"] is None
    assert request("checks", 202, body=body, token=READ_TOKEN) == reg
    request(
        "checks",
        409,
        body={**body, "reference": {**proposed, "texts": ["different"]}},
        token=READ_TOKEN,
    )
    assert (
        request("checks/prepare", body=key, token=READ_TOKEN)["current"][
            "reference"
        ]["texts"]
        == proposed["texts"]
    )
    pending = check("pending", "--job-id", reg["job_id"])
    assert pending["requests"][0]["kind"] == "satisfies"
    assert pending["requests"][0]["actual"] == "Located in Everton."
    assert pending["requests"][0]["evidence"] == proposed["texts"]
    decision = {
        "request_sha256": pending["request_sha256"],
        "decisions": [
            {
                "holds": True,
                "witnesses": [0],
                "basis": "The observed output agrees with the reference.",
            }
        ],
    }
    result = check_json("verify", decision, "--job-id", reg["job_id"])
    assert (
        result["method"] == "independent_review"
        and result["method_version"] == 1
    )
    assert result["outcome"] == "satisfied"
    assert request(f"checks/{result['check_id']}", token=READ_TOKEN) == result
    edited = run_body(
        approval,
        event,
        reference={**proposed, "texts": ["A corrected fact."]},
        confirm_applicability=True,
    )
    request("checks", 409, body=edited, token=READ_TOKEN)
    edited["expected_input"] = reg["input"]
    request("checks", 400, body=edited, token=READ_TOKEN)
    edited["replace_existing"] = True
    replaced = request("checks", 202, body=edited, token=READ_TOKEN)
    assert replaced["id"] == reg["id"] and replaced["input"]["revision"] == "2"
    assert request(f"checks/{result['check_id']}", token=READ_TOKEN) == result
    pending = check("pending", "--job-id", replaced["job_id"])
    result = check_json(
        "verify",
        {
            "request_sha256": pending["request_sha256"],
            "decisions": [
                {
                    "holds": False,
                    "witnesses": [],
                    "basis": "The original answer lacks the corrected fact.",
                }
            ],
        },
        "--job-id",
        replaced["job_id"],
    )
    assert result["outcome"] == "violated"
    inbox = request("findings", token=READ_TOKEN)["findings"]
    finding = inbox[0]
    assert finding["check_id"] == result["check_id"]
    path = f"findings/{finding['id']}/{finding['revision']}"
    newer = {
        **edited,
        "request_id": identity(),
        "expected_input": replaced["input"],
    }
    newer["reference"] = {**proposed, "texts": ["Everton."]}
    queued = request("checks", 202, body=newer, token=READ_TOKEN)
    assert queued["status"] == "pending"
    assert request("findings", token=READ_TOKEN)["findings"] == inbox[1:]
    pending = check("pending", "--job-id", queued["job_id"])
    confirmed = check_json(
        "verify",
        {
            "request_sha256": pending["request_sha256"],
            "decisions": [
                {
                    "holds": True,
                    "witnesses": [0],
                    "basis": "The original answer agrees with the new reference.",
                }
            ],
        },
        "--job-id",
        queued["job_id"],
    )
    assert confirmed["outcome"] == "satisfied"
    assert request("findings", token=READ_TOKEN)["findings"] == inbox[1:]
    assert request(path, token=READ_TOKEN) == {
        "finding": {
            key: value for key, value in finding.items() if key != "summary"
        },
        "current": False,
        "explanation": None,
    }

    missing = task(output={"answer": "Structured value"})
    unknown = request(
        "checks", 202, body=run_body(approval, missing), token=READ_TOKEN
    )
    assert read_result(unknown)["outcome"] == "inconclusive"
    assert read_result(unknown)["input"] is None
    browser = os.environ.get("MEMSCOPE_TEST_RUN_CHECK_FILE")
    if browser:
        Path(browser).write_text(
            task(output="First line.\nSecond line.")["event_id"],
            encoding="utf-8",
        )


def check_import(approval: WireObject) -> None:
    """Freeze data independently without selecting a planned or real subject."""
    event = task(output="Everton.")
    payload = {
        "check": approval,
        "scope": EXECUTION_SOURCE,
        "texts": ["Everton."],
        "source": {
            "kind": "Excerpt",
            "origin": "Independent control / answer",
            "excerpt": "Everton.",
        },
        "placement": {
            "kind": "Subject",
            "subject": event,
            "expected_input": None,
            "confirm_applicability": True,
        },
        "request_id": identity(),
    }
    request("checks/inputs", 403, body=payload, token=EXECUTION_TOKEN)
    data = request("checks/inputs", 202, body=payload, token=READ_TOKEN)
    assert request("checks/inputs", 202, body=payload, token=READ_TOKEN) == data
    prepared = request(
        "checks/prepare",
        body={"check": approval, "subject": event},
        token=READ_TOKEN,
    )
    assert prepared["registration"] is None
    assert prepared["current"]["input"] == data["input"]


def main() -> None:
    """Drive selected tasks through real HTTP and the owner CLI on one Journal."""
    criterion = "The answer must agree with the independent references."
    approval = check_json(
        "approve",
        approval_settings(
            "task_completion",
            EXECUTION_SOURCE,
            name="Finishes",
        ),
    )
    behavior = check_json(
        "approve",
        approval_settings(
            "task_behavior",
            EXECUTION_SOURCE,
            question=criterion,
            attestation_allowed=True,
        ),
    )
    hidden = check_json(
        "approve",
        approval_settings("task_behavior", EXECUTION_SOURCE, private=True),
    )
    hidden_termination = check_json(
        "approve",
        approval_settings("task_completion", EXECUTION_SOURCE, private=True),
    )
    check_termination(approval)
    check_reference(behavior)
    check_import(behavior)
    check_planned_task(hidden)
    subject = task()
    assert all(
        row["check"] != hidden
        for row in request("checks/approvals", token=READ_TOKEN)
    )
    approval_path = f"checks/approvals/{approval['id']}/{approval['revision']}"
    explanation = request(approval_path, token=READ_TOKEN)
    assert explanation["preset"] == "task_completion"
    assert explanation["question"] == {"kind": "preset"}
    assert not explanation["attestation_allowed"]
    behavior_explanation = request(
        f"checks/approvals/{behavior['id']}/{behavior['revision']}",
        token=READ_TOKEN,
    )
    assert behavior_explanation["preset"] == "task_behavior"
    assert behavior_explanation["question"] == {
        "kind": "custom",
        "text": criterion,
    }
    assert behavior_explanation["statement"] == criterion
    assert behavior_explanation["attestation_allowed"]
    request(approval_path, 401)
    request(f"checks/approvals/{approval['id']}/999", 404, token=READ_TOKEN)
    request(
        f"checks/approvals/{hidden['id']}/{hidden['revision']}",
        404,
        token=READ_TOKEN,
    )
    request(
        "checks/prepare",
        404,
        body={"check": hidden, "subject": subject},
        token=READ_TOKEN,
    )
    hidden_result = check_json("run", run_body(hidden, subject))
    request(f"checks/{hidden_result['check_id']}", 404, token=READ_TOKEN)
    inbox = request("findings", token=READ_TOKEN)
    forbidden = check_json("run", run_body(hidden_termination, task("failed")))
    assert (
        check("read-check", "--check-id", forbidden["check_id"])["outcome"]
        == "violated"
    )
    assert request("findings", token=READ_TOKEN) == inbox
    request(f"findings/{forbidden['id']}/1", 404, token=READ_TOKEN)
    print(
        "Selected check admission passed: explicit approval, exact retry, corrections, private results and scoped ownership."
    )


if __name__ == "__main__":
    main()
