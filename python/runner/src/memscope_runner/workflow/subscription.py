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
from memscope_runner.workflow.providers.codex.account import account_environment
from memscope_runner.workflow.providers.codex.credits import CodexProfile
from memscope_runner.workflow.providers.kimi import runtime as kimi
from memscope_runner.workflow.providers.kimi.profile import KimiProfile


def _provider(model: str) -> str:
    """Resolve the same alias boundary enforced by Core."""
    return "kimi" if model.startswith("kimi-code/") else "codex"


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
    """Reserve once, dispatch the saved model and record all known usage."""
    investigation = subject["kind"] == "investigation"
    review: dict[str, object] | None = None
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
    selected = record(budget["analyst" if investigation else "reviewer"])
    provider = _provider(text(selected["model"]))
    profile: CodexProfile | KimiProfile
    if provider == "kimi":
        profile = KimiProfile(
            text(selected["model"]), text(selected["reasoning"])
        )
    else:
        profile = CodexProfile(
            text(selected["model"]), text(selected["reasoning"])
        )
    if status["online"] != "estimated":
        reason = {
            "limit_reached": "An online request limit has been reached.",
            "pending_receipt": "A previous request still needs a usage receipt.",
            "manual_only": "This deployment has no active online enrollment.",
        }.get(text(status["online"]), "Online work is turned off.")
        raise Stopped(
            f"{reason} No new call was started. See Settings → Models and Budget."
        )
    if provider == "codex" and not budget["allow_credits"]:
        raise Stopped(
            "Credit spending is turned off. No new call was started. See Settings → Models and Budget."
        )
    try:
        rates = profile.rates()
    except KeyError as error:
        raise Stopped(
            "Credit pricing is unavailable for the selected model."
        ) from error
    except ValueError as error:
        raise Stopped(
            "The selected Kimi model or reasoning is unavailable."
        ) from error
    seconds = integer(budget["deadline_seconds"])
    attempt = str(uuid4())
    pending: dict[str, object] = {
        "subject": subject,
        "attempt_id": attempt,
        "provider": provider,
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
        grants = (
            account_environment()
            if provider == "codex"
            else kimi.account_environment()
        )
        if investigation:
            grants["MEMSCOPE_READ_TOKEN"] = owner.read_token
            if owner.native_registration.is_file():
                grants["MEMSCOPE_NATIVE_REGISTRATION"] = str(
                    owner.native_registration
                )
        request: dict[str, object] = {"attempt": attempt, "review": review}
        reply = dispatch(
            WORKER,
            provider,
            request,
            database=owner.database,
            connections=grants,
            directory=owner.directory,
            timeout=seconds + 180,
        )
        if provider == "codex":
            final["rates"] = rates
        else:
            if reply.get("status") == "interrupted":
                final["outcome"] = "cancelled"
                raise Stopped(
                    "The Kimi turn reached its deadline. It may have consumed account allowance. See Overview → Usage for recorded usage."
                )
            reply = kimi.result(reply, model=profile.model, review=review)
        usage = record(reply["usage"])
        cost = profile.estimate(usage)
        final.update(
            outcome="cancelled"
            if reply.get("status") == "interrupted"
            else "failed",
            tokens={
                k: str(integer(usage[k + "_tokens"]))
                for k in ("input", "cached_input", "output")
            },
        )
        price = (
            f"{cost:.4f} estimated Credits"
            if cost is not None
            else "price unavailable; counted against the unpriced call limit"
        )
        print(
            f"{text(subject['kind'])} · {profile.model} {profile.reasoning} · "
            f"{usage['input_tokens']} in / {usage['output_tokens']} out · {price}",
            flush=True,
        )
        if reply.get("status", "completed") != "completed":
            raise Stopped(
                "The provider turn did not complete. See Overview → Usage for recorded usage."
            )
        if investigation:
            result = {
                "tools": reply["tools"],
                "proposal_recorded": reply["proposal_recorded"],
            }
            abstention = reply.get("abstention")
            if reply["proposal_recorded"] is False and abstention in (
                "inconclusive",
                "unsupported_task",
                "missing_control",
            ):
                result["abstention"] = abstention
            save_private(directory / f"{attempt}.tools.json", result)
            if "abstention" in result:
                final["abstention"] = result["abstention"]
        else:
            if reply["tools"]:
                raise Stopped("A review attempted to use investigation tools.")
            result = record(reply["answer"])
        final["outcome"] = "completed"
        return result
    except subprocess.TimeoutExpired as error:
        final["outcome"] = "cancelled"
        raise Stopped(
            f"The {provider} request reached its {seconds}-second deadline. It may have consumed account allowance. See Overview → Usage for recorded usage."
        ) from error
    except (ValueError, OSError, KeyError) as error:
        raise Stopped(
            f"{provider} did not return a usable response with complete usage. See Overview → Usage for recorded usage and Settings → Models and Budget for dispatch status."
        ) from error
    finally:
        final["elapsed_ms"] = str(round((monotonic() - start) * 1000))
        save_private(directory / f"{attempt}.receipt.json", final)
        dispatch(WORKER, "usage", final, database=owner.database)
