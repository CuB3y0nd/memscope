"""Verify shared Selected checks, independent references and exact read authority."""

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures.selected_checks import spec, spec_json
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    WireObject,
    request,
    submit,
)


def identity() -> str:
    """Generate a new distinct request, event, or task identity."""
    return str(uuid.uuid4())


def task(outcome: str = "completed", output: object = None) -> WireObject:
    """Ingest an exact task terminal event under the disposable Execution Hook."""
    event = identity()
    submit(
        [
            {
                "event_id": event,
                "run_id": identity(),
                "payload": {
                    "kind": "task_result",
                    "outcome": outcome,
                    "output": output,
                },
            }
        ],
        EXECUTION_TOKEN,
    )
    return {"source_id": EXECUTION_SOURCE, "event_id": event}


def run_body(
    rule: WireObject, subject: WireObject, **fields: object
) -> WireObject:
    """Use one actual subject and explicit observed input precondition."""
    return {
        "rule": rule,
        "subject": subject,
        "request_id": identity(),
        "expected_input": None,
        **fields,
    }


def read_result(registration: WireObject) -> WireObject:
    """Read the exact result assigned by Core through ordinary HTTP."""
    result: object = request(
        f"checks/{registration['check_id']}", token=READ_TOKEN
    )
    assert isinstance(result, dict)
    return result


def check_termination(rule: WireObject) -> None:
    """Static outcomes retain their exact observed subject and current grants."""
    request("findings", 401, token=EXECUTION_TOKEN)
    initial = request("findings", token=READ_TOKEN)
    for native, expectation in [
        ("completed", "satisfied"),
        ("failed", "violated"),
    ]:
        event = task(native)
        body = run_body(rule, event)
        prepared = request(
            "checks/prepare",
            body={"rule": rule, "subject": event},
            token=READ_TOKEN,
        )
        assert (
            prepared["registration"] is None
            and prepared["rule"]["parameter"] is None
        )
        assert prepared["can_run"]
        request("checks", 403, body=body, token=EXECUTION_TOKEN)
        registered = request("checks", 202, body=body, token=READ_TOKEN)
        checked = read_result(registered)
        assert checked["outcome"] == expectation and checked["subject"] == event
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


def check_reference(rule: WireObject) -> None:
    """An approval is explicit, atomic, deduplicated and corrected by revision."""
    event = task(output="Located in Everton.")
    key = {"rule": rule, "subject": event}
    first = request("checks/prepare", body=key, token=READ_TOKEN)
    assert first["registration"] is None and first["current"] is None
    assert first["can_run"] and first["rule"]["parameter"] == "reference"
    proposed = {
        "kind": "New",
        "texts": ["Everton.\nUse the current location.", "Everton."],
        "source": {"kind": "Attestation"},
    }
    body = run_body(rule, event, reference=proposed)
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
    pending = spec("pending", "--job-id", reg["job_id"])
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
    result = spec_json("verify", decision, "--job-id", reg["job_id"])
    assert result["outcome"] == "satisfied"
    assert request(f"checks/{result['check_id']}", token=READ_TOKEN) == result
    edited = run_body(
        rule,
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
    pending = spec("pending", "--job-id", replaced["job_id"])
    result = spec_json(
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
    pending = spec("pending", "--job-id", queued["job_id"])
    confirmed = spec_json(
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
        "checks", 202, body=run_body(rule, missing), token=READ_TOKEN
    )
    assert read_result(unknown)["outcome"] == "inconclusive"
    assert read_result(unknown)["input"] is None
    browser = os.environ.get("MEMSCOPE_TEST_RUN_CHECK_FILE")
    if browser:
        Path(browser).write_text(
            task(output="First line.\nSecond line.")["event_id"],
            encoding="utf-8",
        )


def check_import(rule: WireObject) -> None:
    """Freeze data independently without selecting a planned or real subject."""
    event = task(output="Everton.")
    payload = {
        "rule": rule,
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
    request("specifications/inputs", 403, body=payload, token=EXECUTION_TOKEN)
    data = request("specifications/inputs", 202, body=payload, token=READ_TOKEN)
    assert (
        request("specifications/inputs", 202, body=payload, token=READ_TOKEN)
        == data
    )
    prepared = request(
        "checks/prepare",
        body={"rule": rule, "subject": event},
        token=READ_TOKEN,
    )
    assert prepared["registration"] is None
    assert prepared["current"]["input"] == data["input"]


def observed_attempt(
    input_: WireObject | str | None,
    output: object,
    *,
    session_id: str,
    start_sequence: int = 1,
) -> WireObject:
    """Observe the actual start and result for one isolated task attempt."""
    scope = {
        "run_id": identity(),
        "session_id": session_id,
        "producer_id": identity(),
        "producer_epoch": identity(),
    }
    if input_ is not None:
        submit(
            [
                {
                    **scope,
                    "event_id": identity(),
                    "sequence": str(start_sequence),
                    "payload": {
                        "kind": "task_started",
                        "input": {
                            "status": "available",
                            "text": (
                                input_
                                if isinstance(input_, str)
                                else json.dumps(input_, ensure_ascii=False)
                            ),
                        },
                    },
                }
            ],
            EXECUTION_TOKEN,
        )
    event = identity()
    submit(
        [
            {
                **scope,
                "event_id": event,
                "sequence": "2",
                "payload": {
                    "kind": "task_result",
                    "outcome": "completed",
                    "output": output,
                },
            }
        ],
        EXECUTION_TOKEN,
    )
    return {"source_id": EXECUTION_SOURCE, "event_id": event}


def check_planned_task(rule: WireObject) -> None:
    """Bind the frozen reference only to the matching post-approval entry."""
    planned = {"request_id": identity(), "question": "Où est la gare ?"}
    expected = "La gare est au centre-ville."
    body = {
        "rule": rule,
        "scope": EXECUTION_SOURCE,
        "texts": [expected],
        "source": {
            "kind": "Benchmark",
            "dataset_revision": "fixture-revision",
            "file_digest": "a" * 64,
            "sample_locator": "fixture-task",
            "annotation_locator": "/answer",
            "cutoff": {"session_count": 1, "original_time": None},
            "conversion_version": "fixture-1",
        },
    }

    def preparation(session: str) -> WireObject:
        return {
            **body,
            "placement": {
                "kind": "Planned",
                "slot": "fixture-task",
                "task_input": {"session_id": session, "input": planned},
            },
            "request_id": identity(),
        }

    def submission(event: WireObject, approved: WireObject) -> WireObject:
        return run_body(
            rule,
            event,
            reference={"kind": "Reuse", "data": approved["data"]},
            confirm_applicability=True,
        )

    earlier_session = identity()
    earlier = observed_attempt(planned, expected, session_id=earlier_session)
    assert (
        "unavailable"
        in spec(
            "run",
            "-",
            success=False,
            data=submission(
                earlier,
                spec_json("import-reference", preparation(earlier_session)),
            ),
        )["error"]
    )
    repeated_key = '{"question": "Different value", ' + json.dumps(planned)[1:]
    for observed, sequence in (
        (None, 1),
        ({**planned, "request_id": identity()}, 1),
        ({**planned, "question": "A different task"}, 1),
        (repeated_key, 1),
        (planned, 3),
    ):
        session = identity()
        approved = spec_json("import-reference", preparation(session))
        rejected = observed_attempt(
            observed, expected, session_id=session, start_sequence=sequence
        )
        error = spec(
            "run", "-", data=submission(rejected, approved), success=False
        )
        assert "unavailable" in error["error"]

    reused_session = identity()
    reserved = spec_json("import-reference", preparation(reused_session))
    first = observed_attempt(planned, expected, session_id=reused_session)
    observed_attempt(planned, expected, session_id=reused_session)
    assert (
        "unavailable"
        in spec("run", "-", data=submission(first, reserved), success=False)[
            "error"
        ]
    )

    session = identity()
    prepared = preparation(session)
    request("specifications/inputs", 403, body=prepared, token=READ_TOKEN)
    approved = spec_json("import-reference", prepared)
    assert approved == spec_json("import-reference", prepared)
    assert approved["input"] is None
    foreign = observed_attempt(planned, expected, session_id=identity())
    assert (
        "unavailable"
        in spec("run", "-", data=submission(foreign, approved), success=False)[
            "error"
        ]
    )

    actual = observed_attempt(planned, "Au centre-ville.", session_id=session)
    submitted = submission(actual, approved)
    receipt = spec_json("run", submitted)
    assert receipt["status"] == "pending" and receipt["input"] is not None
    assert receipt == spec_json("run", submitted)
    request(
        "checks/prepare",
        404,
        body={"rule": rule, "subject": actual},
        token=READ_TOKEN,
    )
    pending = spec("pending", "--job-id", receipt["job_id"])
    assert pending["subject"] == actual and pending["data"] == approved["data"]
    assert pending["rule"] == rule
    assert pending["requests"][0]["actual"] == "Au centre-ville."
    assert pending["requests"][0]["evidence"] == [expected]
    result = review_planned_task(receipt, pending)
    assert result["subject"] == actual and result["outcome"] == "satisfied"
    request(f"checks/{result['check_id']}", 404, token=READ_TOKEN)
    duplicate = observed_attempt(planned, expected, session_id=session)
    assert (
        "unavailable"
        in spec(
            "run", "-", data=submission(duplicate, approved), success=False
        )["error"]
    )


def review_planned_task(receipt: WireObject, pending: WireObject) -> WireObject:
    """Submit an explicit review and read it back from the same live Journal."""
    verification = {
        "request_sha256": pending["request_sha256"],
        "decisions": [
            {"holds": True, "witnesses": [0], "basis": "Equivalent place."}
        ],
    }
    with TemporaryDirectory() as directory:
        artifact = Path(directory, "check.json")
        artifact.write_text(
            json.dumps({"registration": receipt, "pending": pending}),
            encoding="utf-8",
        )
        output = Path(directory, "review.json")
        command = [
            sys.executable,
            "-m",
            "benchmarks.evaluators.planned_task",
            "--memscope",
            os.environ["MEMSCOPE_CLI"],
            "review",
            str(artifact),
            str(output),
        ]
        root = Path(__file__).resolve().parents[5]

        def submit_review(payload: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                command,
                cwd=root,
                input=payload,
                text=True,
                capture_output=True,
                check=False,
                timeout=20,
            )

        encoded = json.dumps(verification)
        invalid = (
            (
                json.dumps({**verification, "request_sha256": "0" * 64}),
                "request does not match",
            ),
            (
                encoded.replace(
                    '"holds": true', '"holds": false, "holds": true'
                ),
                "duplicate",
            ),
            (encoded.replace('"holds": true, ', ""), "explicit"),
            ("", "bounded JSON line"),
            (" " * 8192 + encoded, "bounded JSON line"),
        )
        for payload, message in invalid:
            rejected = submit_review(payload)
            assert rejected.returncode != 0 and message in rejected.stderr, (
                rejected.stderr
            )
            assert not output.exists()
        assert spec("pending", "--job-id", receipt["job_id"]) == pending
        reviewed = submit_review(encoded)
        assert reviewed.returncode == 0, reviewed.stderr
        report = json.loads(output.read_text(encoding="utf-8"))
        assert report["verification"] == verification
        assert output.stat().st_mode & 0o777 == 0o600
        result = spec("read-check", "--check-id", report["result"]["check_id"])
        assert report["result"] == result
        assert result["through"] == pending["through"]
        return result


def main() -> None:
    """Drive selected tasks through real HTTP and the owner CLI on one Journal."""
    with TemporaryDirectory() as directory:
        source = Path(directory, "checks.mspec")
        source.write_text(
            """criterion correct = "The answer must agree with the independent references.";
criterion unrelated = "This is outside the approved rule.";
rule finishes {
    on TaskResult as event;
    require event.payload.outcome == TaskOutcome.Completed;
}
rule task_behavior(reference: Collection<String>) {
    on TaskResult as event;
    require semantic.satisfies(actual: content.text(event.payload.output), evidence: reference, criterion: correct);
}
""",
            encoding="utf-8",
        )
        approval = (
            "--source",
            EXECUTION_SOURCE,
            "--basis",
            "Independent integration obligation.",
        )
        rule = spec("approve", str(source), "--rule", "finishes", *approval)
        behavior = spec(
            "approve",
            str(source),
            "--rule",
            "task_behavior",
            *approval,
            "--allow-attestation",
        )
        hidden = spec(
            "approve",
            str(source),
            "--rule",
            "task_behavior",
            *approval,
            "--private",
        )
        hidden_termination = spec(
            "approve", str(source), "--rule", "finishes", *approval, "--private"
        )
    check_termination(rule)
    check_reference(behavior)
    check_import(behavior)
    check_planned_task(hidden)
    subject = task()
    assert all(
        row["rule"] != hidden
        for row in request("specifications", token=READ_TOKEN)
    )
    rule_path = f"specifications/{rule['id']}/{rule['revision']}"
    explanation = request(rule_path, token=READ_TOKEN)
    assert (
        "require event.payload.outcome == TaskOutcome.Completed"
        in (explanation["declaration"])
    )
    assert "rule task_behavior" not in explanation["declaration"]
    assert "criterion" not in explanation["declaration"]
    assert explanation["criteria"] == []
    behavior_explanation = request(
        f"specifications/{behavior['id']}/{behavior['revision']}",
        token=READ_TOKEN,
    )
    criterion = "The answer must agree with the independent references."
    assert behavior_explanation["declaration"].startswith(
        f'criterion correct = "{criterion}";\n\nrule task_behavior('
    )
    assert "rule finishes" not in behavior_explanation["declaration"]
    assert "criterion unrelated" not in behavior_explanation["declaration"]
    assert behavior_explanation["criteria"] == [criterion]
    request(rule_path, 401)
    request(f"specifications/{rule['id']}/999", 404, token=READ_TOKEN)
    request(
        f"specifications/{hidden['id']}/{hidden['revision']}",
        404,
        token=READ_TOKEN,
    )
    request(
        "checks/prepare",
        404,
        body={"rule": hidden, "subject": subject},
        token=READ_TOKEN,
    )
    hidden_result = spec_json("run", run_body(hidden, subject))
    request(f"checks/{hidden_result['check_id']}", 404, token=READ_TOKEN)
    inbox = request("findings", token=READ_TOKEN)
    forbidden = spec_json("run", run_body(hidden_termination, task("failed")))
    assert (
        spec("read-check", "--check-id", forbidden["check_id"])["outcome"]
        == "violated"
    )
    assert request("findings", token=READ_TOKEN) == inbox
    request(f"findings/{forbidden['id']}/1", 404, token=READ_TOKEN)
    print(
        "Selected check admission passed: explicit approval, exact retry, corrections, private results and scoped ownership."
    )


if __name__ == "__main__":
    main()
