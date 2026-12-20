"""Run one isolated structured Kimi Code OAuth turn without application tools."""

import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

from jsonschema import ValidationError, validate  # type: ignore[import-untyped]

from benchmarks.inputs.json_fields import integer, record

_MAX_EVENT_BYTES = 512 * 1024
_MAX_WIRE_BYTES = 2 * 1024 * 1024
_ROOT = Path(__file__).resolve().parents[3]
_CONFIG = _ROOT / "deploy/analyst/kimi.toml"
_AGENT = _ROOT / "deploy/analyst/kimi-agent.md"
_PROVIDER_ENVIRONMENT = (
    "PATH",
    "HOME",
    "XDG_RUNTIME_DIR",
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


def _validate_config(config: Path) -> None:
    """Fail closed before auto-approved print mode can inherit any tool."""
    try:
        parsed = tomllib.loads(config.read_text(encoding="utf-8"))
        tools = record(parsed["tools"])
        enabled = tools["enabled"]
    except (OSError, KeyError, tomllib.TOMLDecodeError) as error:
        raise ValueError(
            "Kimi Code global tool allowlist is unavailable"
        ) from error
    if enabled != ["mcp__memscope__*"]:
        raise ValueError("Kimi Code global tool allowlist is not restricted")
    checked = subprocess.run(
        ["kimi", "doctor", "config", str(config)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
        timeout=30,
    )
    diagnostics = f"{checked.stdout}{checked.stderr}".lower()
    invalid = (
        "unknown top-level key",
        "ignored invalid config",
        "unknown field",
        "unrecognized key",
    )
    if checked.returncode or any(item in diagnostics for item in invalid):
        raise ValueError("Kimi Code rejected the dedicated tool configuration")


def request_json(
    prompt: str,
    instructions_text: str,
    output_schema: object,
    *,
    model: str,
    reasoning: str,
    timeout: int,
) -> tuple[dict[str, object], dict[str, object]]:
    """Return one schema-checked response and its remote token accounting.

    A temporary data root shares only the existing OAuth credential directory.
    The fresh session cannot inherit user configuration, conversation history,
    project instructions, plugins, tools, Journal credentials, or native grants.
    """
    credentials_home = Path(
        os.environ.get("KIMI_CODE_HOME", Path.home() / ".kimi-code")
    )
    credentials = credentials_home / "credentials"
    if not credentials.is_dir():
        raise ValueError("Kimi Code OAuth login is unavailable")
    environment = {
        key: os.environ[key]
        for key in _PROVIDER_ENVIRONMENT
        if key in os.environ
    }
    with TemporaryDirectory(prefix="memscope-kimi-") as directory:
        root = Path(directory)
        work = root / "work"
        home = root / "home"
        work.mkdir()
        home.mkdir()
        shutil.copyfile(_CONFIG, home / "config.toml")
        _validate_config(home / "config.toml")
        (home / "credentials").symlink_to(credentials, target_is_directory=True)
        environment.update(
            KIMI_CODE_HOME=str(home),
            KIMI_CODE_NO_AUTO_UPDATE="1",
            KIMI_DISABLE_TELEMETRY="1",
            KIMI_CODE_BUILTIN_PRODUCT_SKILLS="off",
            KIMI_CODE_SWARM="off",
            KIMI_CODE_WATCH="off",
            KIMI_MODEL_THINKING_EFFORT=reasoning,
        )
        request = (
            f"Approved instructions:\n{instructions_text}\n\n"
            "Required JSON response schema:\n"
            f"{json.dumps(output_schema, ensure_ascii=False)}\n\n"
            f"Bounded evidence payload (JSON):\n{prompt}"
        )
        events = root / "events.jsonl"
        with events.open("wb") as output:
            call = subprocess.run(
                [
                    "kimi",
                    "--model",
                    model,
                    "--prompt",
                    request,
                    "--agent-file",
                    str(_AGENT),
                    "--output-format",
                    "stream-json",
                ],
                cwd=work,
                env=environment,
                stdout=output,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=timeout,
            )
        if call.returncode:
            raise ValueError("The dedicated Kimi Code turn failed")
        with events.open("rb") as data:
            captured = data.read(_MAX_EVENT_BYTES + 1)
        if len(captured) > _MAX_EVENT_BYTES:
            raise ValueError("Kimi Code events exceed the capture limit")
        answer, session_id = _decision(captured, output_schema)
        usage = _usage(home, session_id, model)
    return answer, {
        **usage,
        "requested_model": model,
        "reasoning": reasoning,
    }


def _decision(
    events: bytes, output_schema: object
) -> tuple[dict[str, object], str]:
    """Accept one assistant response and one fresh session, with no tool events."""
    message = None
    session_id = None
    for line in events.splitlines():
        event = record(json.loads(line))
        role = event.get("role")
        kind = event.get("type")
        if role == "assistant":
            content = event.get("content")
            if (
                message is not None
                or not isinstance(content, str)
                or event.get("tool_calls")
            ):
                raise ValueError("Expected one structured Kimi Code response")
            message = record(json.loads(content))
            try:
                validate(message, output_schema)
            except ValidationError as error:
                raise ValueError(
                    "Kimi Code response does not match the approved schema"
                ) from error
        elif role == "meta" and kind == "session.resume_hint":
            candidate = event.get("session_id")
            if session_id is not None or not isinstance(candidate, str):
                raise ValueError("Expected one fresh Kimi Code session")
            session_id = candidate
        elif role != "meta" or kind != "system.version":
            raise ValueError("Unexpected tool or event in the Kimi Code turn")
    if message is None or session_id is None:
        raise ValueError(
            "Kimi Code response or session identity is unavailable"
        )
    return message, session_id


def _usage(home: Path, session_id: str, model: str) -> dict[str, object]:
    """Read only this ephemeral session's complete remote usage record."""
    wires = list(home.glob(f"sessions/*/{session_id}/agents/main/wire.jsonl"))
    if len(wires) != 1:
        raise ValueError("Kimi Code usage evidence is unavailable")
    with wires[0].open("rb") as data:
        captured = data.read(_MAX_WIRE_BYTES + 1)
    if len(captured) > _MAX_WIRE_BYTES:
        raise ValueError("Kimi Code session evidence exceeds the capture limit")
    records = []
    for line in captured.splitlines():
        event = record(json.loads(line))
        if event.get("type") == "usage.record":
            records.append(event)
    if len(records) != 1:
        raise ValueError("Expected one Kimi Code turn usage record")
    event = records[0]
    if event.get("agentId") != "main" or event.get("usageScope") != "turn":
        raise ValueError("Kimi Code returned an unrelated usage scope")
    if event.get("model") != model:
        raise ValueError("Kimi Code usage names a different model")
    usage = record(event["usage"])
    if usage.get("source", "remote") != "remote":
        raise ValueError("Kimi Code usage is estimated or incomplete")
    other = integer(usage["inputOther"])
    cached = integer(usage.get("inputCacheRead", 0))
    creation = integer(usage.get("inputCacheCreation", 0))
    output = integer(usage["output"])
    if min(other, cached, creation, output) < 0:
        raise ValueError("Kimi Code returned negative token accounting")
    return {
        "method": "kimi_code_oauth",
        "input_tokens": other + cached + creation,
        "cached_input_tokens": cached,
        "output_tokens": output,
    }
