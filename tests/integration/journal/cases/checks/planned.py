"""Bind independent inputs to the actual task in a frozen workload."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures.selected_checks import check, check_json
from fixtures.subjects import identity, run_body
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    WireObject,
    request,
    submit,
)


def _observed_attempt(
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


def check_planned_task(approval: WireObject) -> None:
    """Bind the frozen reference only to the matching post-approval entry."""
    planned = {"request_id": identity(), "question": "Où est la gare ?"}
    expected = "La gare est au centre-ville."
    body = {
        "check": approval,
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
            approval,
            event,
            reference={"kind": "Reuse", "data": approved["data"]},
            confirm_applicability=True,
        )

    earlier_session = identity()
    earlier = _observed_attempt(planned, expected, session_id=earlier_session)
    assert (
        "unavailable"
        in check(
            "run",
            "-",
            success=False,
            data=submission(
                earlier,
                check_json("import-reference", preparation(earlier_session)),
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
        approved = check_json("import-reference", preparation(session))
        rejected = _observed_attempt(
            observed, expected, session_id=session, start_sequence=sequence
        )
        error = check(
            "run", "-", data=submission(rejected, approved), success=False
        )
        assert "unavailable" in error["error"]

    reused_session = identity()
    reserved = check_json("import-reference", preparation(reused_session))
    first = _observed_attempt(planned, expected, session_id=reused_session)
    _observed_attempt(planned, expected, session_id=reused_session)
    assert (
        "unavailable"
        in check("run", "-", data=submission(first, reserved), success=False)[
            "error"
        ]
    )

    session = identity()
    prepared = preparation(session)
    request("checks/inputs", 403, body=prepared, token=READ_TOKEN)
    approved = check_json("import-reference", prepared)
    assert approved == check_json("import-reference", prepared)
    assert approved["input"] is None
    foreign = _observed_attempt(planned, expected, session_id=identity())
    assert (
        "unavailable"
        in check("run", "-", data=submission(foreign, approved), success=False)[
            "error"
        ]
    )

    actual = _observed_attempt(planned, "Au centre-ville.", session_id=session)
    submitted = submission(actual, approved)
    receipt = check_json("run", submitted)
    assert receipt["status"] == "pending" and receipt["input"] is not None
    assert receipt == check_json("run", submitted)
    request(
        "checks/prepare",
        404,
        body={"check": approval, "subject": actual},
        token=READ_TOKEN,
    )
    pending = check("pending", "--job-id", receipt["job_id"])
    assert pending["subject"] == actual and pending["data"] == approved["data"]
    assert pending["check"] == approval
    assert pending["requests"][0]["actual"] == "Au centre-ville."
    assert pending["requests"][0]["evidence"] == [expected]
    result = _review_planned_task(receipt, pending)
    assert result["subject"] == actual and result["outcome"] == "satisfied"
    request(f"checks/{result['check_id']}", 404, token=READ_TOKEN)
    duplicate = _observed_attempt(planned, expected, session_id=session)
    assert (
        "unavailable"
        in check(
            "run", "-", data=submission(duplicate, approved), success=False
        )["error"]
    )


def _review_planned_task(
    receipt: WireObject, pending: WireObject
) -> WireObject:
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
            "benchmarks.evaluators.behavior.planned_task",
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
        assert check("pending", "--job-id", receipt["job_id"]) == pending
        reviewed = submit_review(encoded)
        assert reviewed.returncode == 0, reviewed.stderr
        report = json.loads(output.read_text(encoding="utf-8"))
        assert report["verification"] == verification
        assert output.stat().st_mode & 0o777 == 0o600
        result = check("read-check", "--check-id", report["result"]["check_id"])
        assert report["result"] == result
        assert result["through"] == pending["through"]
        return result
