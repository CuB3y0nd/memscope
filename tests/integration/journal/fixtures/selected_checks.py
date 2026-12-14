"""Persist public Selected check controls through the ordinary local CLI."""

import json
import os
import subprocess
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

from transport.http import EXECUTION_SOURCE, EXECUTION_TOKEN, WireObject, submit

TERMINATION_RULE = """rule completes {
    on TaskResult as event;
    require event.payload.outcome == TaskOutcome.Completed;
}
"""


def record_terminal_events(
    runs: tuple[str, str], session_id: str
) -> tuple[str, str]:
    """Record distinct outcomes for the authorized task and the sibling."""
    event_ids = (str(uuid.uuid4()), str(uuid.uuid4()))
    submit(
        [
            {
                "event_id": event_id,
                "run_id": run_id,
                "session_id": session_id,
                "payload": {"kind": "task_result", "outcome": outcome},
            }
            for event_id, run_id, outcome in zip(
                event_ids, runs, ("completed", "failed"), strict=True
            )
        ],
        EXECUTION_TOKEN,
    )
    return event_ids


def persist_termination_checks(
    event_ids: tuple[str, str], through: str
) -> tuple[WireObject, WireObject]:
    """Approve one public rule and select its two already-recorded events."""
    with TemporaryDirectory(dir=Path.cwd()) as directory:
        source = Path(directory, "termination.mspec")
        source.write_text(TERMINATION_RULE, encoding="utf-8")
        rule = spec(
            *[
                "approve",
                str(source),
                "--rule",
                "completes",
                "--source",
                EXECUTION_SOURCE,
                "--basis",
                "The preflight control must reach successful task termination.",
            ]
        )

    def evaluate(event_id: str) -> WireObject:
        registration = spec_json(
            "run",
            {
                "rule": rule,
                "subject": {
                    "source_id": EXECUTION_SOURCE,
                    "event_id": event_id,
                },
                "request_id": str(uuid.uuid4()),
                "expected_input": None,
            },
        )
        result = spec("read-check", "--check-id", registration["check_id"])
        assert result["subject"] == {
            "source_id": EXECUTION_SOURCE,
            "event_id": event_id,
        }
        assert result["through"] == through
        return result

    approved = evaluate(event_ids[0])
    sibling = evaluate(event_ids[1])
    assert approved["outcome"] == "satisfied"
    assert sibling["outcome"] == "violated"
    assert approved["check_id"] != sibling["check_id"]
    return approved, sibling


def spec_command(
    *arguments: str, data: WireObject | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the local CLI with the disposable owner DSN and no bearer tokens."""
    return subprocess.run(
        [os.environ["MEMSCOPE_CLI"], "spec", *arguments],
        env={"DATABASE_URL": os.environ["DATABASE_URL"]},
        input=None if data is None else json.dumps(data),
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )


def spec(
    *arguments: str, success: bool = True, data: WireObject | None = None
) -> WireObject:
    """Read the CLI's structured response or expected failure."""
    result = spec_command(*arguments, data=data)
    if not success:
        assert result.returncode != 0
        return {"error": result.stderr}
    assert result.returncode == 0, result.stderr
    payload: object = json.loads(result.stdout)
    assert isinstance(payload, dict)
    return payload


def spec_json(action: str, data: WireObject, *arguments: str) -> WireObject:
    """Give one typed local check request through stdin without retaining a file."""
    return spec(action, "-", *arguments, data=data)
