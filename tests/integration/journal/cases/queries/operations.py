"""Reconcile costs for a public check, including a cancelled cumulative turn."""

import json
import os
import subprocess
from uuid import uuid4

from transport.http import INGEST_TOKEN, READ_TOKEN, WireObject, request


def record(receipt: WireObject, *, accepted: bool = True) -> None:
    """Exercise the owner command, never a receipt endpoint on the browser."""
    result = subprocess.run(
        [os.environ["MEMSCOPE_CLI"], "record-usage", "-"],
        input=json.dumps(receipt),
        env={"DATABASE_URL": os.environ["DATABASE_URL"]},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert (result.returncode == 0) is accepted, result.stderr
    if accepted:
        assert json.loads(result.stdout) == receipt["attempt_id"]


def verify_usage(check_id: str) -> None:
    """Check authorization, cumulative totals, late charges and idempotent retries."""
    request("operations", 401, token=INGEST_TOKEN)
    attempt: WireObject = {
        "attempt_id": str(uuid4()),
        "subject": {"kind": "review", "check_id": check_id},
        "provider": "codex",
        "model": "test-model",
        "speed": "standard",
        "reasoning": "low",
        "outcome": "pending",
        "elapsed_ms": "125",
        "tokens": {"input": "100", "cached_input": "0", "output": "1"},
    }
    record(
        attempt | {"subject": {"kind": "review", "check_id": str(uuid4())}},
        accepted=False,
    )
    record(attempt)
    record(attempt)
    pending = request("operations", token=READ_TOKEN)
    assert pending["online"] == "pending_receipt"
    assert pending["usage"][0]["estimated_credits"] is None
    record(attempt | {"elapsed_ms": "50"}, accepted=False)
    final = attempt | {
        "elapsed_ms": "60000",
        "outcome": "cancelled",
        "tokens": {"input": "10000", "cached_input": "6000", "output": "1000"},
        "rates": {
            "input": "25",
            "cached_input": "1.25",
            "output": "125",
            "source": "https://learn.chatgpt.com/docs/pricing#token-rates",
            "date": "2026-12-17",
        },
    }
    record(final)
    record(final)
    record(final | {"outcome": "completed"}, accepted=False)
    usage = request("operations", token=READ_TOKEN)["usage"]
    assert len(usage) == 1
    row = usage[0]
    assert row["attempts"] == "1" and row["failed"] == "1"
    assert row["input_tokens"] == "10000" and row["elapsed_ms"] == "60000"
    assert (
        row["estimated_credits"] == "0.2325" and row["charged_credits"] is None
    )
    record(final | {"charged_credits": "0.12"})
    record(final | {"charged_credits": "0.01"}, accepted=False)
    result = request("operations", token=READ_TOKEN)
    assert result["usage"][0]["charged_credits"] == "0.12"
    assert result["included_quota"] == "unknown"
