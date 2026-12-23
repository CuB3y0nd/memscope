"""Meter every role using the same explicit, Journal-scoped reservation."""

import json
import subprocess
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import uuid4

from memscope_runner.fields import integer, record, text
from memscope_runner.worker import WORKER, dispatch, save_private
from memscope_runner.workflow import Owner, Stopped
from memscope_runner.workflow.codex import account_environment
from memscope_runner.workflow.credits import Profile

MAX_REVIEW_INPUT_BYTES = 64 * 1024


def encode_review_input(payload: object) -> str:
    """Measure and send reviewer payloads using the same JSON representation."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def object_schema(properties: dict[str, object]) -> dict[str, object]:
    """Require every response field and reject unrelated output."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def turn(
    owner: Owner,
    root: Path,
    subject: dict[str, object],
    payload: object = None,
    instructions: str | None = None,
    schema: dict[str, object] | None = None,
    *,
    cancel: Event | None = None,
) -> dict[str, object]:
    """Reserve once, send no identifiers, record all known usage even on failure.

    Subscription timeouts only bound local waiting. An unmatched receipt
    prevents further estimated dispatch until the owner reconciles it.
    """
    investigation = subject["kind"] == "investigation"
    review = None
    if investigation:
        if any(value is not None for value in (payload, instructions, schema)):
            raise ValueError(
                "An Analyst must obtain its assignment through MCP"
            )
    else:
        encoded = encode_review_input(payload)
        if (
            not instructions
            or not schema
            or len(encoded.encode()) > MAX_REVIEW_INPUT_BYTES
        ):
            raise ValueError("Missing or oversized review input")
        review = {
            "input": encoded,
            "instructions": instructions,
            "schema": schema,
        }
    status = owner.api("operations")
    budget = record(status["budget"])
    if status["online"] != "estimated" or not budget["allow_credits"]:
        reason = {
            "limit_reached": "The estimated Credit limit has been reached.",
            "pending_receipt": "A previous request still needs a usage receipt.",
            "manual_only": "This deployment has no active online enrollment.",
        }.get(text(status["online"]), "Online work is turned off.")
        raise Stopped(
            f"{reason} No new call was started. See Setup → Operations."
        )
    selected = record(
        budget["analyst" if subject["kind"] == "investigation" else "reviewer"]
    )
    profile = Profile(text(selected["model"]), text(selected["reasoning"]))
    try:
        rates = profile.rates()
    except KeyError as error:
        raise Stopped(
            "Credit pricing is unavailable for the selected model."
        ) from error
    seconds = integer(budget["deadline_seconds"])
    attempt = str(uuid4())
    pending: dict[str, object] = {
        "subject": subject,
        "attempt_id": attempt,
        "provider": "codex",
        "model": profile.model,
        "reasoning": profile.reasoning or None,
        "speed": "standard",
        "outcome": "pending",
        "elapsed_ms": "0",
        "tokens": None,
    }
    if cancel is not None and cancel.is_set():
        raise Stopped("The application stopped before dispatch.")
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
        grants = account_environment()
        if investigation:
            grants["MEMSCOPE_READ_TOKEN"] = owner.read_token
            if owner.native_registration.is_file():
                grants["MEMSCOPE_NATIVE_REGISTRATION"] = str(
                    owner.native_registration
                )
        reply = dispatch(
            WORKER,
            "codex",
            {"kind": "reserved", "attempt": attempt, "review": review},
            database=owner.database,
            connections=grants,
            directory=owner.directory,
            timeout=seconds + 180,
        )
        usage = record(reply["usage"])
        cost = profile.estimate(usage)
        final.update(
            outcome="cancelled"
            if reply["status"] == "interrupted"
            else "failed",
            rates=rates,
            tokens={
                k: str(integer(usage[k + "_tokens"]))
                for k in ("input", "cached_input", "output")
            },
        )
        print(
            f"{text(subject['kind'])} · {profile.model} {profile.reasoning} · "
            f"{usage['input_tokens']} in / {usage['output_tokens']} out · "
            f"{cost:.4f} estimated Credits",
            flush=True,
        )
        if reply["status"] != "completed":
            raise Stopped(
                "The provider turn did not complete. Check its usage receipt."
            )
        if investigation:
            result = {
                "tools": reply["tools"],
                "proposal_recorded": reply["proposal_recorded"],
            }
            save_private(directory / f"{attempt}.tools.json", result)
        else:
            if reply["tools"]:
                raise Stopped("A review attempted to use investigation tools.")
            result = record(reply["answer"])
        final["outcome"] = "completed"
        return result
    except subprocess.TimeoutExpired as error:
        final["outcome"] = "cancelled"
        raise Stopped(
            f"The Codex request reached its {seconds}-second deadline. It may have consumed Credits. Check the receipt in Settings before resuming."
        ) from error
    except (ValueError, OSError, KeyError) as error:
        raise Stopped(
            "Codex did not return a usable response with complete usage. Check account access and Setup → Operations before resuming."
        ) from error
    finally:
        final["elapsed_ms"] = str(round((monotonic() - start) * 1000))
        save_private(directory / f"{attempt}.receipt.json", final)
        dispatch(WORKER, "usage", final, database=owner.database)
