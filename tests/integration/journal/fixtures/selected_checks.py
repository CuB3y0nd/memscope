"""Persist Selected check controls through the ordinary local CLI."""

import json
import os
import subprocess
import uuid
from dataclasses import dataclass

from transport.http import EXECUTION_SOURCE, EXECUTION_TOKEN, WireObject, submit


def approval_settings(
    preset: str,
    source: str,
    *,
    name: str | None = None,
    mode: str = "selected",
    private: bool = False,
    basis: str | None = None,
    question: str | None = None,
    attestation_allowed: bool = False,
    empty_reference_allowed: bool = False,
    fact_supply_verified: bool = False,
) -> WireObject:
    """Prepare a typed approval without granting evidence or registering work."""
    return {
        "request_id": str(uuid.uuid4()),
        "preset": preset,
        "name": name or preset.replace("_", " ").capitalize(),
        "question": {"kind": "preset"}
        if question is None
        else {"kind": "custom", "text": question},
        "source_id": source,
        "mode": mode,
        "private": private,
        "basis": basis,
        "attestation_allowed": attestation_allowed,
        "empty_reference_allowed": empty_reference_allowed,
        "fact_supply_verified": fact_supply_verified,
        "investigation": {"trigger": "manual", "initial_evidence": []},
    }


@dataclass(frozen=True)
class TerminationChecks:
    """Independent positive, sibling, and held check receipts for the probe."""

    approved: WireObject
    sibling: WireObject
    held: WireObject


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
                event_ids, runs, ("cancelled", "failed"), strict=True
            )
        ],
        EXECUTION_TOKEN,
    )
    return event_ids


def persist_termination_checks(
    event_ids: tuple[str, str], through: str
) -> TerminationChecks:
    """Persist public and held results against the same historical cut."""
    approval = check_json(
        "approve",
        approval_settings(
            "task_completion",
            EXECUTION_SOURCE,
            basis="The preflight control must reach successful task termination.",
        ),
    )
    held_approval = check_json(
        "approve",
        approval_settings(
            "task_completion",
            EXECUTION_SOURCE,
            private=True,
            basis="Owner-only check on the same observed task.",
        ),
    )

    def evaluate(approval_ref: WireObject, event_id: str) -> WireObject:
        registration = check_json(
            "run",
            {
                "check": approval_ref,
                "subject": {
                    "source_id": EXECUTION_SOURCE,
                    "event_id": event_id,
                },
                "request_id": str(uuid.uuid4()),
                "expected_input": None,
            },
        )
        result = check("read-check", "--check-id", registration["check_id"])
        assert result["subject"] == {
            "source_id": EXECUTION_SOURCE,
            "event_id": event_id,
        }
        assert result["through"] == through
        return result

    approved = evaluate(approval, event_ids[0])
    sibling = evaluate(approval, event_ids[1])
    held = evaluate(held_approval, event_ids[0])
    assert approved["outcome"] == "violated"
    assert sibling["outcome"] == "violated"
    assert held["outcome"] == "violated"
    assert len({item["check_id"] for item in (approved, sibling, held)}) == 3
    return TerminationChecks(approved, sibling, held)


def check_command(
    *arguments: str, data: WireObject | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the local CLI with the disposable owner DSN and no bearer tokens."""
    return subprocess.run(
        [
            os.environ["MEMSCOPE_CLI"],
            "check",
            *arguments,
        ],
        env={"DATABASE_URL": os.environ["DATABASE_URL"]},
        input=None if data is None else json.dumps(data),
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )


def check(
    *arguments: str, success: bool = True, data: WireObject | None = None
) -> WireObject:
    """Read the CLI's structured response or expected failure."""
    result = check_command(*arguments, data=data)
    if not success:
        assert result.returncode != 0
        return {"error": result.stderr}
    assert result.returncode == 0, result.stderr
    payload: object = json.loads(result.stdout)
    assert isinstance(payload, dict)
    return payload


def check_json(action: str, data: WireObject, *arguments: str) -> WireObject:
    """Give one typed local check request through stdin without retaining a file."""
    return check(action, "-", *arguments, data=data)
