"""Reconcile costs for a public check, including a cancelled cumulative turn."""

import json
import os
import subprocess
from uuid import uuid4

from transport.http import INGEST_TOKEN, READ_TOKEN, WireObject, request


def owner(
    service: str, data: WireObject, *, accepted: bool = True
) -> WireObject:
    """Exercise the private worker without giving the browser its credentials."""
    result = subprocess.run(
        [os.environ["MEMSCOPE_WORKER"]],
        input=json.dumps({"service": service, "request": data}),
        env={"DATABASE_URL": os.environ["DATABASE_URL"]},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert (result.returncode == 0) is accepted, result.stderr
    return dict(json.loads(result.stdout)) if accepted else {}


def record(receipt: WireObject, *, accepted: bool = True) -> None:
    """Match terminal receipts to their original attempts."""
    result = owner("usage", receipt, accepted=accepted)
    if accepted:
        assert result["attempt_id"] == receipt["attempt_id"]


def verify_usage(check_id: str) -> None:
    """Check authorization, cumulative totals, late charges and idempotent retries."""
    path = "overview?zone=Asia%2FShanghai&days=7"
    request(path, 401, token=INGEST_TOKEN)
    attempt: WireObject = {
        "attempt_id": str(uuid4()),
        "subject": {"kind": "review", "check_id": check_id},
        "provider": "codex",
        "model": "gpt-6.1-terra",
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
    usage = request(path, token=READ_TOKEN)["usage"]
    assert usage["estimated_credits"] == "0"
    assert usage["reference_usd"] is None
    assert usage["unpriced_usd_attempts"] == "1"
    assert usage["review"]["unpriced_attempts"] == "1"
    assert usage["review"]["timed_attempts"] == "0"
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
    record(
        final
        | {
            "attempt_id": str(uuid4()),
            "provider": "local",
            "model": "local-fixture",
            "speed": None,
            "rates": None,
        }
    )
    usage = request(path, token=READ_TOKEN)["usage"]
    assert usage["analyst"]["attempts"] == "0"
    assert usage["review"]["attempts"] == "1"
    assert usage["review"]["median_elapsed_ms"] == "60000"
    assert usage["review"]["input_tokens"] == "10000"
    assert usage["review"]["cached_input_tokens"] == "6000"
    assert usage["review"]["output_tokens"] == "1000"
    assert usage["estimated_credits"] == "0.2325"
    assert usage["reference_usd"] == "0.0093"
    assert usage["unpriced_usd_attempts"] == "0"
    assert [day["review_usd"] for day in usage["days"]] == ["0"] * 6 + [
        "0.0093"
    ]
    assert [day["review_credits"] for day in usage["days"]] == ["0"] * 6 + [
        "0.2325"
    ]
    record(final | {"charged_credits": "0.12"})
    record(final | {"charged_credits": "0.01"}, accepted=False)
    result = request(path, token=READ_TOKEN)["usage"]
    assert "charged_credits" not in result
    assert result["estimated_credits"] == "0.2325"
    assert result["reference_usd"] == "0.0093"

    for fields in ({"speed": "fast"}, {"model": "test-model"}):
        record(
            final
            | {
                "attempt_id": str(uuid4()),
                "elapsed_ms": "0",
                "tokens": {"input": "1", "cached_input": "0", "output": "0"},
                "rates": None,
                "charged_credits": "0",
            }
            | fields
        )
    partial = request(path, token=READ_TOKEN)["usage"]
    assert partial["reference_usd"] == "0.0093"
    assert partial["unpriced_usd_attempts"] == "2"


def verify_dispatch(
    checks: list[WireObject],
    jobs: list[str],
    hidden: WireObject,
    independent_job: str,
) -> None:
    """Check enrollment, one reservation per job, reconciliation and stale grants."""
    owner("enroll", hidden, accepted=False)
    assert request("settings", token=READ_TOKEN)["analyst"] == "unavailable"
    for approved in checks:
        assert owner("enroll", approved) == approved
    settings = request("operations", token=READ_TOKEN)
    assert settings["online"] == "paused"
    assert request("settings", token=READ_TOKEN)["analyst"] == "available"
    initial = settings["budget"]

    def reserve(
        batch: list[str],
        revision: str,
        *,
        accepted: bool = False,
        reasoning: str = "medium",
    ) -> WireObject:
        receipt = {
            "subject": {"kind": "screening", "jobs": batch},
            "attempt_id": str(uuid4()),
            "provider": "codex",
            "model": "gpt-6.1-terra",
            "reasoning": reasoning,
            "speed": "standard",
            "outcome": "pending",
            "elapsed_ms": "0",
        }
        owner(
            "reserve",
            {"receipt": receipt, "revision": revision},
            accepted=accepted,
        )
        return receipt

    reserve(jobs[:1], initial["revision"])
    request(
        "operations/budget",
        400,
        token=READ_TOKEN,
        body=initial
        | {"analyst": {"model": "account-test-model", "reasoning": "medium"}},
    )
    request(
        "operations/budget",
        token=READ_TOKEN,
        body=initial | {"allow_credits": True, "credit_limit": "1"},
    )
    revision = request("operations", token=READ_TOKEN)["budget"]["revision"]
    reserve(jobs[:1], initial["revision"])
    reserve(jobs, revision)
    reserve([jobs[0], jobs[0]], revision)
    reserve(jobs[:1], revision, reasoning="low")
    first = reserve(jobs[:1], revision, accepted=True)
    reserve(jobs[1:], revision)
    record(first | {"outcome": "completed", "charged_credits": "0.2"})
    reserve(jobs[:1], revision)
    second = reserve(jobs[1:], revision, accepted=True)
    record(second | {"outcome": "cancelled"})
    assert (
        request("operations", token=READ_TOKEN)["online"] == "pending_receipt"
    )
    record(second | {"outcome": "cancelled", "charged_credits": "0.9"})
    assert request("operations", token=READ_TOKEN)["online"] == "limit_reached"

    budget = request("operations", token=READ_TOKEN)["budget"]
    request(
        "operations/budget",
        token=READ_TOKEN,
        body=budget | {"allow_credits": True, "credit_limit": "100"},
    )
    revision = request("operations", token=READ_TOKEN)["budget"]["revision"]
    assert initial["unpriced_call_limit"] == 0
    kimi = {
        "subject": {"kind": "screening", "jobs": [independent_job]},
        "attempt_id": str(uuid4()),
        "provider": "kimi",
        "model": "kimi-code/k3.1-pro",
        "speed": "standard",
        "reasoning": "low",
        "outcome": "pending",
        "elapsed_ms": "0",
    }
    owner("reserve", {"receipt": kimi, "revision": revision}, accepted=False)
    budget = request("operations", token=READ_TOKEN)["budget"]
    request(
        "operations/budget",
        token=READ_TOKEN,
        body=budget
        | {
            "allow_credits": False,
            "credit_limit": "0",
            "unpriced_call_limit": 1,
            "reviewer": {"model": "kimi-code/k3.1-pro", "reasoning": "low"},
        },
    )
    revision = request("operations", token=READ_TOKEN)["budget"]["revision"]
    for mismatch in ({"model": "gpt-6.1-terra"}, {"reasoning": "medium"}):
        owner(
            "reserve",
            {
                "receipt": kimi | mismatch | {"attempt_id": str(uuid4())},
                "revision": revision,
            },
            accepted=False,
        )
    owner("reserve", {"receipt": kimi, "revision": revision}, accepted=True)
    # A screening reservation cannot open an investigation or be used again.
    wrong_role = {"attempt": kimi["attempt_id"], "review": None}
    owner("kimi", wrong_role, accepted=False)
    owner(
        "kimi",
        wrong_role
        | {"review": {"instructions": "Review.", "input": "{}", "schema": {}}},
        accepted=False,
    )
    record(
        kimi
        | {
            "outcome": "completed",
            "elapsed_ms": "2500",
            "tokens": {"input": "123", "cached_input": "20", "output": "9"},
        }
    )
    result = request("operations", token=READ_TOKEN)
    assert result["online"] == "limit_reached"
    owner(
        "reserve",
        {"receipt": kimi | {"attempt_id": str(uuid4())}, "revision": revision},
        accepted=False,
    )
