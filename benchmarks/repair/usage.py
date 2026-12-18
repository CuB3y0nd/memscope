"""Attribute public comparison calls without sending task text to the ledger."""

import json
import subprocess
from collections.abc import Mapping
from pathlib import Path
from uuid import UUID

from benchmark_agent.profile import PROFILE

from benchmarks.inputs.json_fields import integer, items, record, text


def _counter(value: object) -> str | None:
    """Keep absent usage distinct from a measured zero."""
    return None if value is None else str(integer(value))


def _receipt(
    call: dict[str, object],
    subject: Mapping[str, object],
) -> dict[str, object]:
    """Bind one gateway invocation to its actual stage and frozen model."""
    role = {
        "/v1/chat/completions": "answer",
        "/v1/embeddings": "embedding",
    }[text(call["operation"])]
    elapsed = call["elapsed_seconds"]
    if not isinstance(elapsed, (int, float)) or elapsed < 0:
        raise ValueError("Missing or invalid elapsed time")
    received = _counter(call["input_tokens"])
    model = PROFILE["answer"] if role == "answer" else PROFILE["embedding"]
    if call["model"] != model["name"] or not isinstance(
        call["completed"], bool
    ):
        raise ValueError("The gateway response lacks a qualified model outcome")
    return {
        "attempt_id": str(UUID(text(call["request_id"]))),
        "subject": subject,
        "provider": "local",
        "model": model["name"],
        "outcome": "completed" if call["completed"] else "failed",
        "elapsed_ms": str(round(elapsed * 1000)),
        "tokens": None
        if received is None
        else {
            "input": received,
            "cached_input": _counter(call.get("cached_input_tokens")),
            "output": _counter(call["output_tokens"]),
        },
    }


def record_attempt(
    binary: Path, origin: str, receipt: dict[str, object]
) -> None:
    """Attach one owner-supplied receipt without forwarding application grants."""
    subprocess.run(
        [binary, "record-usage", "-"],
        input=json.dumps(receipt).encode(),
        env={"DATABASE_URL": origin},
        capture_output=True,
        timeout=15,
        check=True,
    )


def record_usage(
    binary: Path,
    origin: str,
    execution: Path,
    subject: Mapping[str, object],
) -> int:
    """Reconcile calls already recorded by one application attempt.

    Only the owner submits metadata for a published comparison or its
    authorized fresh checks. A retry uses the same provider request IDs.
    If metering fails, replay the receipt from disk without repeating the
    experiment or the native edit.
    """
    calls = items(record(json.loads(execution.read_bytes()))["model_calls"])
    for call in calls:
        record_attempt(binary, origin, _receipt(record(call), subject))
    return len(calls)
