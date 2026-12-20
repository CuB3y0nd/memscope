"""Run a bounded structured Codex subscription turn without application tools."""

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmarks.inputs.json_fields import integer, record

_MAX_EVENT_BYTES = 512 * 1024
_PROVIDER_ENVIRONMENT = (
    "PATH",
    "HOME",
    "CODEX_HOME",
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


def account_environment() -> dict[str, str]:
    """Share the same restricted login environment for discovery and inference."""
    return {
        key: os.environ[key]
        for key in _PROVIDER_ENVIRONMENT
        if key in os.environ
    }


def request_json(
    prompt: str,
    instructions_text: str,
    output_schema: object,
    *,
    model: str,
    reasoning: str,
    timeout: int,
) -> tuple[dict[str, object], dict[str, object]]:
    """Run one ephemeral turn from an empty directory and retain reported usage.

    Forward the user's login environment without passing Journal credentials.
    The caller approves egress and bounds the input before dispatch.
    """
    with TemporaryDirectory(prefix="memscope-codex-") as directory:
        work = Path(directory)
        schema = work / "response.json"
        schema.write_text(json.dumps(output_schema), encoding="utf-8")
        instructions = work / "instructions.txt"
        instructions.write_text(
            instructions_text,
            encoding="utf-8",
        )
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
                    # The account's unrelated capabilities cannot help a sealed
                    # judgment, and their schemas consume input on every turn.
                    "--disable",
                    "apps",
                    "--disable",
                    "plugins",
                    "--disable",
                    "image_generation",
                    "--disable",
                    "memories",
                    "--disable",
                    "external_agent_memory_import",
                    "--disable",
                    "multi_agent_v2",
                    "--disable",
                    "multi_agent",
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
                    *(
                        [
                            "-c",
                            "model_reasoning_effort=" + json.dumps(reasoning),
                        ]
                        if reasoning
                        else []
                    ),
                    "--model",
                    model,
                    "--output-schema",
                    str(schema),
                    "--json",
                    "-",
                ],
                cwd=work,
                env=account_environment(),
                input=prompt.encode(),
                stdout=output,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=timeout,
            )
        if call.returncode:
            raise ValueError("The dedicated Codex turn failed")
        with events.open("rb") as data:
            captured = data.read(_MAX_EVENT_BYTES + 1)
        if len(captured) > _MAX_EVENT_BYTES:
            raise ValueError("Codex events exceed the capture limit")
    answer, usage = _decision(captured)
    return answer, {**usage, "requested_model": model, "reasoning": reasoning}


def _decision(events: bytes) -> tuple[dict[str, object], dict[str, object]]:
    """Accept one completed agent response from a turn with no tool calls."""
    message = None
    usage = None
    for line in events.splitlines():
        event = record(json.loads(line))
        kind = event["type"]
        if kind in ("error", "turn.failed"):
            raise ValueError("The Codex attempt did not complete cleanly")
        if kind in ("item.started", "item.updated", "item.completed"):
            item = record(event["item"])
            if item["type"] not in ("reasoning", "agent_message"):
                raise ValueError(
                    f"Unexpected Codex turn item type: {item['type']}"
                )
            if kind == "item.completed" and item["type"] == "agent_message":
                if message is not None or not isinstance(item["text"], str):
                    raise ValueError("Expected one structured Codex response")
                message = json.loads(item["text"])
        elif kind == "turn.completed":
            if usage is not None:
                raise ValueError("Expected one completed Codex turn")
            usage = record(event["usage"])
    if message is None or usage is None:
        raise ValueError("Codex response or token accounting is unavailable")
    return record(message), {
        "method": "codex_subscription",
        "input_tokens": integer(usage["input_tokens"]),
        "cached_input_tokens": integer(usage["cached_input_tokens"]),
        "output_tokens": integer(usage["output_tokens"]),
    }
