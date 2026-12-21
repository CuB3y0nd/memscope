"""One explicitly enrolled estimated-cost route for the isolated example."""

import json
import os
import subprocess
from pathlib import Path
from time import monotonic
from uuid import uuid4

from benchmarks.evaluators.journal import dispatch, save_private
from benchmarks.evaluators.providers import codex, kimi
from benchmarks.evaluators.providers.credits import KimiProfile, Profile
from benchmarks.inputs.json_fields import integer, items, record, text
from benchmarks.repair.usage import record_attempt
from benchmarks.walkthrough import Stopped
from benchmarks.walkthrough.runtime import WORKER, Journal

PROVIDER = os.environ.get("MEMSCOPE_ANALYST_PROVIDER", "kimi")
if PROVIDER == "kimi":
    request_json = kimi.request_json
elif PROVIDER == "codex":
    request_json = codex.request_json
else:
    raise ValueError("MEMSCOPE_ANALYST_PROVIDER must be kimi or codex")


def _kimi_attempts(status: dict[str, object]) -> int:
    """Sum Core's exact decimal attempt counters without float coercion."""
    total = 0
    for row in items(status["usage"]):
        usage = record(row)
        if usage["provider"] != "kimi":
            continue
        raw = text(usage["attempts"])
        if (
            not raw.isascii()
            or not raw.isdigit()
            or (len(raw) > 1 and raw.startswith("0"))
        ):
            raise ValueError("Expected a canonical decimal attempt count")
        total += int(raw)
    return total


def object_schema(properties: dict[str, object]) -> dict[str, object]:
    """Require every response field and reject unrelated output."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def turn(
    owner: Journal,
    root: Path,
    subject: dict[str, object],
    payload: object,
    instructions: str,
    schema: dict[str, object],
    *,
    scope_deadline: float | None = None,
) -> dict[str, object]:
    """Reserve once, send no identifiers, record all known usage even on failure.

    Subscription timeouts only bound local waiting. An unmatched receipt
    prevents further estimated dispatch until the owner reconciles it.
    """
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if len(encoded.encode()) > 64 * 1024:
        raise ValueError("Evidence exceeds the approved turn envelope")
    status = owner.api("operations")
    budget = record(status["budget"])
    if status["online"] != "estimated":
        reason = {
            "limit_reached": "An online request limit has been reached.",
            "pending_receipt": "A previous request still needs a usage receipt.",
            "manual_only": "This deployment has no active online enrollment.",
        }.get(text(status["online"]), "Online work is turned off.")
        raise Stopped(
            f"{reason} No new call was started. See Setup → Operations."
        )
    if PROVIDER == "kimi":
        unpriced_limit = integer(budget["unpriced_call_limit"])
        attempts = _kimi_attempts(status)
        if attempts >= unpriced_limit:
            raise Stopped(
                "The unpriced call limit has been reached. No new call was started. See Setup → Operations."
            )
    elif not budget["allow_credits"]:
        raise Stopped(
            "Credit spending is turned off. No new call was started. See Setup → Operations."
        )
    investigation = subject["kind"] == "investigation"
    selected = record(budget["analyst" if investigation else "reviewer"])
    profile: Profile | KimiProfile
    if PROVIDER == "kimi":
        profile = KimiProfile(
            "kimi-code/kimi-for-coding", "high" if investigation else "low"
        )
    else:
        profile = Profile(text(selected["model"]), text(selected["reasoning"]))
    try:
        rates = profile.rates()
    except KeyError as error:
        raise Stopped(
            "Credit pricing is unavailable for the selected model."
        ) from error
    seconds = integer(budget["deadline_seconds"])
    if scope_deadline is not None:
        seconds = min(seconds, int(scope_deadline - monotonic()) - 10)
    if seconds < 1:
        raise Stopped(
            "The evidence grant expired before dispatch. No investigation was sent."
        )
    attempt = str(uuid4())
    pending: dict[str, object] = {
        "subject": subject,
        "attempt_id": attempt,
        "provider": PROVIDER,
        "model": profile.model,
        "reasoning": profile.reasoning or None,
        "speed": "standard",
        "outcome": "pending",
        "elapsed_ms": "0",
        "tokens": None,
    }
    directory = root / "meter"
    directory.mkdir(exist_ok=True, mode=0o700)
    save_private(directory / f"{attempt}.request.json", pending)
    try:
        reserved = dispatch(
            WORKER,
            "reserve",
            {"revision": budget["revision"], "receipt": pending},
            database=owner.database,
        )
    except (ValueError, subprocess.TimeoutExpired) as error:
        raise Stopped(
            "The reservation could not be confirmed. No new call was sent. Check the current budget and work status."
        ) from error
    if reserved.get("attempt_id") != attempt:
        raise ValueError("An unmatched dispatch reservation stopped the run")
    start = monotonic()
    final = {**pending, "outcome": "failed"}
    try:
        answer, usage = request_json(
            encoded,
            instructions,
            schema,
            model=profile.model,
            reasoning=profile.reasoning,
            timeout=seconds,
        )
        cost = profile.estimate(usage)
        final.update(
            outcome="completed",
            tokens={
                k: str(integer(usage[k + "_tokens"]))
                for k in ("input", "cached_input", "output")
            },
        )
        if rates is not None:
            final["rates"] = rates
        price = (
            f"{cost:.4f} estimated Credits"
            if cost is not None
            else "price unavailable; counted against the unpriced call limit"
        )
        print(
            f"{text(subject['kind'])} · {profile.model} {profile.reasoning} · "
            f"{usage['input_tokens']} in / {usage['output_tokens']} out · "
            f"{price}",
            flush=True,
        )
        return answer
    except subprocess.TimeoutExpired as error:
        final["outcome"] = "cancelled"
        raise Stopped(
            f"The {PROVIDER} request reached its {seconds}-second deadline. It may have consumed Credits. Check the receipt in Setup before resuming."
        ) from error
    except (ValueError, OSError, KeyError) as error:
        raise Stopped(
            f"{PROVIDER} did not return a usable response with complete usage. Check account access and Setup → Operations before resuming."
        ) from error
    finally:
        final["elapsed_ms"] = str(round((monotonic() - start) * 1000))
        save_private(directory / f"{attempt}.receipt.json", final)
        record_attempt(WORKER, owner.database, final)
