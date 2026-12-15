"""Dispatch a single approved, tool-free development evaluation and meter it."""

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from benchmarks.inputs.json_fields import integer, record

_MAX_EVENT_BYTES = 512 * 1024
_TURN_SECONDS = 90
MAX_INPUT_BYTES = 128 * 1024
_PROVIDER_ENVIRONMENT = (
    "PATH",
    "HOME",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS",
    "LANG",
    "LC_ALL",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "https_proxy",
    "http_proxy",
    "all_proxy",
    "no_proxy",
)


def run_turn(
    model: str,
    effort: str,
    instruction: str,
    evidence: str,
    output_schema: dict[str, object],
) -> tuple[dict[str, object], dict[str, object]]:
    """Use a fresh Codex subscription turn outside the repository.

    Only the supplied text goes into the request. The caller must authorize
    the model and outgoing evidence. A deadline and a local payload limit
    bound the test, but cannot impose a provider-side credit ceiling.
    """
    if not evidence or len(evidence.encode()) > MAX_INPUT_BYTES:
        raise ValueError("Evidence exceeds the approved turn boundary")
    start = monotonic()
    environment = {
        key: os.environ[key]
        for key in _PROVIDER_ENVIRONMENT
        if key in os.environ
    }
    with TemporaryDirectory(prefix="memscope-semantic-") as directory:
        work = Path(directory)
        schema = work / "decision.json"
        schema.write_text(json.dumps(output_schema), encoding="utf-8")
        instructions = work / "instructions.txt"
        instructions.write_text(instruction, encoding="utf-8")
        events = work / "events.jsonl"
        with events.open("wb") as output:
            call = subprocess.run(
                [
                    "codex",
                    "--ask-for-approval",
                    "never",
                    "exec",
                    "--ignore-user-config",
                    "--sandbox",
                    "read-only",
                    "--skip-git-repo-check",
                    "--ephemeral",
                    "--disable",
                    "shell_tool",
                    "--disable",
                    "shell_snapshot",
                    "--disable",
                    "hooks",
                    "--disable",
                    "tool_suggest",
                    "-c",
                    'web_search="disabled"',
                    "-c",
                    "project_doc_max_bytes=0",
                    "-c",
                    "skills.include_instructions=false",
                    "-c",
                    f"model_instructions_file={json.dumps(str(instructions))}",
                    "-c",
                    f'model_reasoning_effort="{effort}"',
                    "--model",
                    model,
                    "--output-schema",
                    str(schema),
                    "--json",
                    "-",
                ],
                cwd=work,
                env=environment,
                input=evidence.encode(),
                stdout=output,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=_TURN_SECONDS,
            )
        if call.returncode:
            raise ValueError("The dedicated Codex turn failed")
        with events.open("rb") as data:
            captured = data.read(_MAX_EVENT_BYTES + 1)
        if len(captured) > _MAX_EVENT_BYTES:
            raise ValueError("Codex evaluation events exceed the capture limit")
    answer, usage = read_turn(captured)
    return answer, {
        "method": "codex_subscription",
        "requested_model": model,
        "reasoning": effort,
        "elapsed_seconds": round(monotonic() - start, 3),
        **usage,
    }


def read_turn(events: bytes) -> tuple[dict[str, object], dict[str, int]]:
    """Accept one completed agent response from a turn with no tool calls."""
    message = None
    usage = None
    for line in events.splitlines():
        if usage is not None:
            raise ValueError("Unexpected event after the completed turn")
        event = record(json.loads(line))
        kind = event["type"]
        if kind in ("error", "turn.failed"):
            raise ValueError("The Codex attempt did not complete cleanly")
        if kind in ("item.started", "item.updated", "item.completed"):
            item = record(event["item"])
            if item["type"] not in ("reasoning", "agent_message"):
                raise ValueError(
                    f"Unexpected semantic turn item type: {item['type']}"
                )
            if kind == "item.completed" and item["type"] == "agent_message":
                if message is not None or not isinstance(item["text"], str):
                    raise ValueError("Expected one structured Codex response")
                message = json.loads(item["text"])
        elif kind == "turn.completed":
            if message is None:
                raise ValueError("The turn ended without a decision")
            usage = record(event["usage"])
    if message is None or usage is None:
        raise ValueError("Codex response or token accounting is unavailable")
    counts = {
        key: integer(usage[key])
        for key in ("input_tokens", "cached_input_tokens", "output_tokens")
    }
    if (
        min(counts.values()) < 0
        or counts["cached_input_tokens"] > counts["input_tokens"]
    ):
        raise ValueError("Invalid turn accounting")
    return record(message), counts


def object_schema(fields: dict[str, object]) -> dict[str, object]:
    """Require all listed keys on structured model replies and reject extras."""
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }
